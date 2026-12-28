"""AlgaDoc. Offline global Sentinel-2 history and field matchups, independent of the live worker."""
import argparse,collections,contextlib,csv,datetime as dt,fcntl,gzip,importlib,io,json,os,shutil,subprocess,sys,tempfile
from pathlib import Path
from unittest.mock import patch
sys.dont_write_bytecode=True
HERE=Path(__file__).resolve().parent
S2=HERE.parent/'AlgaDoc-stage2'
sys.path.insert(0,str(S2))
series=importlib.import_module('AlgaDoc-series')
c=importlib.import_module('AlgaDoc-campaign')
s,q,op,t=series.s,series.q,series.op,series.t
W=op.CACHE/'AlgaDoc-stage4'
S3=HERE.parent/'AlgaDoc-stage3'
W.mkdir(exist_ok=True,parents=True)
SENSOR=series.DEST.name
PAIR=series.PAIRS.name
AUDIT=series.AUDIT.name
GLOB='AlgaDoc-global-audit.json'
SUMS='AlgaDoc-checksums.json'
STATION='AlgaDoc-stations.json.gz'
FIELD=s.FIELD/'AlgaDoc-v3'
PRIORITY='AlgaDoc-station-priority.csv.gz'
COVER='AlgaDoc-optical-coverage.csv.gz'
check,save,digest,read=op.check,op.save,op.digest,c.read
gz=lambda f:json.loads(gzip.decompress(f.read_bytes()))
def records(f):
    return list(csv.DictReader(io.StringIO(gzip.decompress(f.read_bytes()).decode('utf-8-sig'))))

def guard(event,args):
    if event in ('socket.connect','socket.getaddrinfo'):
        raise PermissionError('offline only')
    paths=[]
    if event=='open' and args[2] & (os.O_RDWR|os.O_WRONLY|os.O_CREAT|os.O_TRUNC):
        paths=[args[0]]
    if event in ('os.mkdir','os.rmdir','os.remove','os.symlink','os.chmod','os.truncate'):
        paths=[args[0]]
    if event=='os.rename':paths=args[:2]
    for p in paths:
        if isinstance(p,int):continue
        resolved=Path(os.fsdecode(p)).resolve()
        check(any(resolved.is_relative_to(root) for root in (op.CACHE,HERE)),'blocked_write '+str(resolved))
        check(not resolved.is_relative_to(c.W) and not resolved.is_relative_to(op.CACHE/'AlgaDoc-stage3'),'old_cache_read_only')

def folders(dest):
    s.HERE=dest
    series.BASE=S3/SENSOR
    series.AUDIT=dest/AUDIT
    series.DEST=dest/SENSOR
    series.PAIRS=dest/PAIR

def station_snapshot(dest):
    from modules.outlook import field_import
    root=field_import.SOURCE.resolve()
    if not (root/'AlgaDoc-audit.json').exists():root=FIELD
    manifest=read(root/'AlgaDoc-audit.json')
    notice=(root/'AlgaDoc-MIT.txt').read_bytes()
    check(digest(notice)==manifest['sha256']['MIT.txt'] and b'MIT License' in notice,'notice')
    check(digest((root/'AlgaDoc-matches.csv.gz').read_bytes())==manifest['sha256']['matches.csv.gz'],'field_matches')
    stamp=s.now()
    input_audit=read(s.DATA/'AlgaDoc-station-import.json')
    audit=dict(snapshot_utc=stamp.isoformat(),field_root=str(root.relative_to(op.ROOT)),
               integrated_input_sha256=input_audit['input_sha256'])
    corrected={}
    geoms={}
    event_path=root/'AlgaDoc-event-coordinates.csv.gz'
    if event_path.exists():
        check(digest(event_path.read_bytes())==manifest['sha256']['event-coordinates.csv.gz'],'events_checksum')
        audit['event_coordinates_sha256']=manifest['sha256']['event-coordinates.csv.gz']
        known={m['key']:m['sha256'] for m in manifest['inputs']}
        for raw in records(event_path):
            if raw['metric']!='chlorophyll':continue
            key=raw['geometry_file']
            check(Path(key).name==key and raw['station_kind']=='sampling_event','event_record')
            if key not in geoms:
                content=(s.RAW/('AlgaDoc-'+key)).read_bytes()
                check(digest(content)==known[key],'event_geometry')
                obj=json.loads(content)
                check(obj['spatialReference']['wkid']==4326 and not obj.get('exceededTransferLimit'),'event_crs')
                geoms[key]={f['attributes']['Hylak_id']:f for f in obj['features']}
            check(raw['id'] not in corrected,'duplicate_event_id')
            corrected[raw['id']]=raw
    dropped=collections.Counter()
    updated=[]
    rows=[]
    geo=W/'AlgaDoc-polygons'
    with patch.object(s,'FIELD',root),patch.object(s,'lake_path',lambda i:geo/f'AlgaDoc-{i}.json'), \
        patch.dict(s.ZONES,{'Brazil':'America/Manaus','Slovenia':'Europe/Ljubljana'}),patch.object(s,'ALLOWED',s.ALLOWED|{'MIT'}):
        for f in s.field_rows(stamp,audit):
            if f['id'] in corrected:
                event=corrected[f['id']]
                for k in ('country','source_file','source_record','station','date','hylak_id','time_local','metric','value','unit','method'):
                    check(f[k]==event[k],'event_changed_'+k)
                pt=float(event['lon']),float(event['lat'])
                check(s.contains(geoms[event['geometry_file']][f['hydrolakes']],[pt])[0],'event_outside')
                check(dt.datetime.fromisoformat(event['observed_by_utc'])<=stamp,'future_event')
                f.update(event)
                f.update(lon=pt[0],lat=pt[1])
                updated.append(f['id'])
            if f['station_kind']=='station_center_only':
                dropped['center_without_sample_location']+=1
                continue
            if f['license']=='MIT':
                check(f['source'].startswith('EPFL LéXPLORE') and f['source_url'] in
                      ('https://api.datalakes-eawag.ch/datasets/809','https://api.datalakes-eawag.ch/datasets/851'),'license_scope')
            if f['country']=='Brazil':
                check(-62<f['lon']<-57 and -4<f['lat']<0,'check_brazil_time_zone')
            rows.append(f)
        check(set(updated)==set(corrected),'not_all_events_verified')
        audit['event_coordinates_checked']=len(updated)
        rows.extend(s.wqp_rows(stamp,audit))
        check(len({f['id'] for f in rows})==len(rows),'station_id_collision')
        s.existing(rows,stamp,audit)
    by=collections.defaultdict(list)
    for r in rows:by[r['hydrolakes']].append(r)
    summary=[]
    for i,rr in sorted(by.items()):
        days={r['date'] for r in rr}
        missing={r['date'] for r in rr if not r['olci_pm1'] and not r['glcd_pm1']}
        summary.append(dict(hydrolakes=i,country=rr[0]['country'],dataset=rr[0]['dataset'],
               field_rows=len(rr),stations=len({r['station'] for r in rr}),days=len(days),
               first=min(days),last=max(days),without_both_pm1=len(missing),
               glcd_exact=len({r['date']for r in rr if r['glcd_day']}),
               olci_exact=len({r['date']for r in rr if r['olci_day']}),reserved=int(i in q.RESERVED)))
    audit.update(rows=len(rows),lakes=len(summary),field_days=sum(v['days'] for v in summary),
                 country_rows=dict(collections.Counter(r['country']for r in rows)),
                 gap_lake_days=sum(v['without_both_pm1']for v in summary),excluded_by_design=dict(dropped))
    key=W/('AlgaDoc-stations-'+stamp.strftime('%Y%m%dT%H%M%SZ')+'.json.gz')
    save(key,dict(rows=rows,summary=summary,audit=audit))
    op.atomic(dest/'AlgaDoc-MIT.txt',notice)
    s.table(dest/PRIORITY,summary,list(summary[0]))
    series.SAMPLES=key
    print('observations',audit['rows'],audit['country_rows'],'excluded',dropped,'snapshot',key.name,flush=True)
    return key

batchcheck=importlib.import_module('AlgaDoc-verify-batch')
KEYS=series.KEYS
START_HASHES=batchcheck.fingerprint()
def manifest(dest):
    values={str(p.relative_to(dest)):digest(p.read_bytes()) for p in sorted(dest.rglob('AlgaDoc-*'))
            if p.is_file() and p.name!=SUMS}
    save(dest/SUMS,values)
    return values

def summarize(history):
    by={l['hydrolakes']:l for l in history['lakes'] if l['days']}
    def ids(fun):return sorted(i for i,l in by.items() if fun(l['days']))
    all4=lambda r:all(r[k] is not None for k in KEYS)
    seasonal=ids(lambda rows:any(r[KEYS[1]] is not None for r in rows))
    return dict(stats=history['stats'],countries=sorted(set(l['country']for l in by.values())),
        by_country=dict(collections.Counter(l['country']for l in by.values())),
        repeated=ids(lambda rows:len(rows)>=2),repeated_45d=ids(lambda rows:any(r[KEYS[0]] is not None for r in rows)),
        season=seasonal,season_countries=sorted(set(by[i]['country'] for i in seasonal)),
        season_latest=ids(lambda rows:rows[-1][KEYS[1]] is not None),
        all_four=ids(lambda rows:any(all4(r)for r in rows)),
        all_four_latest=ids(lambda rows:all4(rows[-1])),
        all_four_days=sum(all4(r) for l in by.values()for r in l['days']),
        unknown_publication=sum(not r['comparisons_created'] for l in by.values()for r in l['days']),
        season_gaps=dict(collections.Counter(r['gaps']['season']for l in by.values()for r in l['days']if r['season_delta_median'] is None)))

def inventory():
    # Atomic pieces from stage2 and both operational caches. Never identify the day by the filename.
    rows=series.inventory()
    return {i:sorted(v) for i,v in rows.items()}

def candidate(root,station_file,rebuild=None):
    dest=root/batchcheck.source_dir()
    folders(dest)
    series.SAMPLES=station_file
    body=gz(station_file)
    if rebuild:
        old=gz(rebuild/SENSOR)
        stamp=dt.datetime.fromisoformat(old['snapshot_utc'])
        files=series.frozen(old)
    else:
        files=inventory()
        stamp=s.now()
    check(not s.stamps(body['rows'],stamp),'future_station_inputs')
    check(dt.datetime.fromisoformat(body['audit']['snapshot_utc'])<=stamp,'station_cutoff')
    for f in body['rows']:
        check(f['station_kind']!='station_center_only','excluded_station_center')
        check(f['date']<=str(stamp.date()) and (not f['available_utc']or dt.datetime.fromisoformat(f['available_utc'])<=stamp),'station_future')
    h=op.compile_history(stamp.date(),files)
    h['snapshot_utc']=stamp.isoformat()
    check(not h['issues'],str(h['issues'][:3]))
    change=series.diff(h)
    s.ZONES.update(Brazil='America/Manaus',Slovenia='Europe/Ljubljana')
    links,maps=series.inspect(h,stamp,body)
    rows=series.summarize
    pairs=rows(links)
    before_pairs=records(S3/PAIR)
    key=lambda r:(r['field_id'],int(r['hydrolakes']),r['satellite_date_utc'])
    check(set(map(key,before_pairs))<=set(map(key,links)),'lost_station_pair')
    old=gz(S3/SENSOR)
    previous=summarize(old)
    current=summarize(h)
    added={k:sorted(set(v)-set(previous[k])) for k,v in current.items() if isinstance(v,list)}
    lost={k:sorted(set(previous[k])-set(v)) for k,v in current.items() if isinstance(v,list)}
    any4=lambda m:all(m[k] is not None for k in KEYS)
    audit=dict(snapshot_utc=stamp.isoformat(),stats=h['stats'],comparison=change,previous=previous,
            current=current,added=added,lost=lost,station_audit=body['audit'],station_snapshot=station_file.name,
            station_sha256=digest(station_file.read_bytes()),linked=pairs,
            same_day=rows([m for m in links if m['delta_local_days']==0]),
            strict_pre_sample=rows([m for m in links if m['strict_pre_sample']==1]),
            within_24h=rows([m for m in links if m['all_scenes_within_24h']==1]),
            real_field=rows([m for m in links if m['dataset']=='AlgaDoc-field']),
            wqp_reference=rows([m for m in links if m['dataset']=='WQP']),
            paired_metrics={k:sum(m[k] is not None for m in links)for k in KEYS},
            prior_pairs=len(before_pairs),extra_pairs=len(links)-len(before_pairs),
            campaign={l['hydrolakes']:len(l['days'])for l in h['lakes']
                      if l['days'] and l['polygon'].startswith('optical/AlgaDoc-stage2/')},
            export=sorted(maps))
    context=importlib.import_module('AlgaDoc-context')
    old_context=read(rebuild/AUDIT)['hydrology'] if rebuild else None
    audit['hydrology']=context.inspect(s,op,W,h,dest,old_context)
    cover=[]
    for lake in h['lakes']:
        i=lake['hydrolakes']
        rr=lake['days']
        line=dict(hydrolakes=i,country=lake['country'],name=lake['name'],polygon=lake['polygon'],grid=lake['grid_sha256'],
                  days=len(rr),first=rr[0]['date'] if rr else '',last=rr[-1]['date'] if rr else '',
                  lowest_coverage=min((r['coverage']for r in rr),default=''),
                  highest_coverage=max((r['coverage']for r in rr),default=''),all_four=sum(map(any4,rr)),
                  reflectance_m=lake['reflectance_m'],grid_validation=lake['grid_validation'],
                  station_links=sum(m['hydrolakes']==i for m in links),
                  season_dates='|'.join(r['date']for r in rr if r['season_delta_median'] is not None),
                  gaps_latest=json.dumps(rr[-1]['gaps'] if rr else lake['gaps'],sort_keys=True,separators=(',',':')))
        line.update({k:sum(r[k] is not None for r in rr) for k in KEYS})
        cover.append(line)
    s.table(dest/COVER,cover,list(cover[0]))
    s.table(dest/PRIORITY,body['summary'],list(body['summary'][0]))
    s.table(dest/PAIR,links,series.COLUMNS)
    save(dest/SENSOR,h)
    save(dest/AUDIT,audit)
    for i,data in maps.items():
        save(dest/'export'/f'AlgaDoc-spatial-{i}.json',data)
    manifest(dest)
    if rebuild:
        for name in (COVER,PRIORITY,PAIR,SENSOR,AUDIT,context.NAME):
            check((rebuild/name).read_bytes()==(dest/name).read_bytes(),'changed_snapshot_'+name)
    print('snapshot',h['stats'],'stations',pairs,'new seasonal',added['season'],flush=True)
    return h,links,audit

def queue_status():
    # A single read. No worker changes, no plan writes.
    bridge=read(c.BRIDGE)
    stage=read(c.PLAN)
    main_raw=q.PLAN.read_bytes()
    main=json.loads(main_raw)
    net=read(c.TRAFFIC)
    auto=read(op.CACHE/'AlgaDoc-transfer.json')
    lock=subprocess.run(['/usr/sbin/lsof','-n','-Fp',str(c.LOCK)],capture_output=True,text=True)
    owners=[int(r[1:])for r in lock.stdout.splitlines() if r.startswith('p')]
    def alive(pid):
        if not pid:return False
        proc=subprocess.run(['ps','-p',str(pid),'-o','command='],capture_output=True,text=True)
        return 'AlgaDoc-campaign.py' in proc.stdout or 'AlgaDoc-queue.py' in proc.stdout
    owner=owners[0] if len(owners)==1 else None
    job_pid=bridge['worker']
    auto_pid=bridge.get('auto_pid')
    paused=bridge['auto_status']=='paused'
    statuses=collections.Counter(v.get('status','')for v in main['state'].values())
    integrity=digest(op.pack(main['order']))==bridge['saved_order']
    snapshot=digest((c.W/'AlgaDoc-suspended.json').read_bytes())
    check(snapshot==bridge['suspended_sha256'],'suspended_snapshot_changed')
    check(not set(stage['order']).intersection(set(main['order'][:110])|q.RESERVED),'queue_overlap')
    check(0<=net['received']<=net['charged']<=250000000,'field_budget')
    check(0<=auto['received']<=auto['charged']<=c.AUTO_CAP and c.AUTO_CAP==bridge['auto_cap'],'automatic_budget')
    check(len(owners)<=1,'multiple_lock_owners')
    if paused:
        check(integrity and digest(main_raw)==snapshot,'paused_plan_changed')
    brief={}
    for i in stage['order']:
        st=stage['state'].get(str(i),{})
        brief[i]=dict(country=stage['targets'][str(i)]['country'],stages=st.get('completed',[]),
                    days=sorted(st.get('good',{})),rejections=st.get('bad',{}),
                    gap=st.get('gap'),errors=st.get('errors',[]))
    return dict(checked_utc=s.now().isoformat(),lock_holders=owners,pause_flag=c.PAUSE.exists(),transfer=bridge,
             saved_queue_verified=integrity,saved_file_unchanged=digest(main_raw)==snapshot,
             auto_spend=auto,auto_remaining_bytes=c.AUTO_CAP-auto['charged'],auto_counts=dict(statuses),
             station_spend=net,station_jobs=brief,station_has_lock=owner==job_pid and alive(job_pid),
             automatic_has_lock=bool(auto_pid and owner==auto_pid and alive(auto_pid)),
             campaign_status=bridge['campaign_status'],auto_status=bridge['auto_status'])

def quality():
    return importlib.import_module('AlgaDoc-quality').run()

def check_output(path):
    checks=read(path/SUMS)
    for name,v in checks.items():
        p=(path/name).resolve()
        check(p.is_relative_to(path.resolve()) and digest(p.read_bytes())==v,'checksum '+name)
    return checks

def handoff(a,compat,tests,queue,h,checks):
    cur,old=a['current'],a['previous']
    current=cur['stats']
    stats=compat['batch']
    counts=lambda z:' / '.join(str(z['metrics'][k]) for k in KEYS)
    inc=a['comparison']
    season=', '.join(f"{l['hydrolakes']} ({l['country']})" for l in h['lakes']if l['hydrolakes']in a['added']['season'])or 'нет'
    ratios=a['linked']
    release=str(compat['importer_input'])
    status='полевой процесс' if queue['station_has_lock'] else 'auto-ndci9' if queue['automatic_has_lock'] else 'нет подтверждённого владельца'
    hydro=a['hydrology']
    timeline=stats['all_timeline_sentinel2']
    return f"""# AlgaDoc · четвёртый срез Sentinel-2

Срез {a['snapshot_utc']}, съёмки {current['first']} … {current['last']}. Этап 3 сохранён.

| Показатель | Этап 3 | Этот срез |
|---|---:|---:|
| Водоёмов | {old['stats']['lakes']} | {current['lakes']} |
| Озеро-дней | {old['stats']['lake_days']} | {current['lake_days']} |
| Дат UTC | {old['stats']['dates']} | {current['dates']} |
| Водоёмов с повторными датами | {len(old['repeated'])} | {len(cur['repeated'])} |
| Водоёмов с сезонной нормой хотя бы раз | {len(old['season'])} | {len(cur['season'])} |
| Из них с нормой на последней съёмке | {len(old['season_latest'])} | {len(cur['season_latest'])} |
| Озеро-дней с метриками 2 / 3 / 4 / 5 | {counts(old['stats'])} | {counts(current)} |
| Озеро-дней со всеми четырьмя | {old['all_four_days']} | {cur['all_four_days']} |
| Связей с полевыми пробами | {a['prior_pairs']} | {ratios['pairs']} |

Съёмки в {len(cur['countries'])} странах. Новая сезонная норма — {season}. Для неё нужны две разные прошлые годовщины в пределах ±30 суток, 20 совместимых ячеек и 10% площади. Для темпа нужна предыдущая дата за 45 суток, для доли роста NDCI ≥0,05 — две. В истории {cur['unknown_publication']} озеро-дней без точного времени доступности сравнения. Не использовать их задним числом в прогнозе. Пропуски и покрытия по ID указаны в `AlgaDoc-optical-coverage.csv.gz`, по дням в истории.

Полевые соответствия охватывают {ratios['lakes']} водоёмов и {ratios['lake_days']} спутниковых озеро-дней. Из {ratios['pairs']} строк {a['same_day']['pairs']} относятся к той же местной дате, {a['within_24h']['pairs']} укладываются в 24 часа по всем тайлам, {ratios['valid_center']} имеют пригодную ячейку станции, {a['strict_pre_sample']['pairs']} прошли строгую проверку доступности спутниковой истории до пробы. Центры станций без точной привязки исключены. WQP оставлен только по ссылке. Измерения по глубинам и по полигону не взаимозаменяемы. Для обучения пары не применялись.

Слой № 9 пересекается по ID с {len(hydro['intersecting_ids']['9'])} оптическими рядами. Датированных совпадений с отметками уровня GWM — {hydro['links']['9']}. Для № 10 пересечений по ID с измерениями разности температур по глубине — {len(hydro['intersecting_ids']['10'])}, совпадений по местному календарному дню — {hydro['links']['10']}. В `AlgaDoc-optical-context.csv.gz` они отделены от проб хлорофилла. Совпадение календарных дат не подтверждает синхронность или доступность на момент прогноза. Проверка batch охватила оба исходных продукта. Календарь с 2023 года содержит {timeline['lake_days']} оптических озеро-дней, полный архив включает и ранние даты.

## Импорт

Текущий `modules/outlook/optical_series.py` в тестируемой версии читает `{release}/`. Для подключения выбрать **каталог этого среза целиком** в пути src основного импортёра. Три обязательных файла — `{SENSOR}`, `{PAIR}`, `{SUMS}`. Не складывать с прежним срезом. Выполнить основной импорт и затем batch отдельными процессами. Кэш исходных кадров должен быть доступен. Файлы `export/` пригодны для проверки карт. Импортёр сам строит карты и сохраняет тепловые данные.

История SHA-256 `{checks[SENSOR]}`. Станции SHA-256 `{checks[PAIR]}`. Прошли {tests['passed']} офлайн-проверок. Из блоков COG повторно собраны {tests['field_campaign_replayed']} озеро-дней полевой очереди. Изолированный batch проверил {stats['index_verified']} оптических рядов из {stats['catalogue']} строк каталога и {stats['timeline_verified']} строк календаря. Детали и версии кода — в `{GLOB}`. Модель и сайт не менялись.

На {queue['checked_utc']} слот занимает {status}. Полевая очередь `{queue['campaign_status']}`, auto-ndci9 `{queue['auto_status']}`. Лимит исходной очереди с учётом уже потраченного — {queue['transfer']['auto_cap']/1e6:.3f} МБ. Остаток на момент сверки — {queue['auto_remaining_bytes']/1e6:.3f} МБ. Контрольная сумма порядка заданий — `{queue['transfer']['saved_order']}`. Дополнительных сетевых запросов этот срез не делает. Команды из `tasks/AlgaDoc-optical/AlgaDoc-stage4/`

```bash
export PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$HOME/.cache/algadoc/research/deps" TMPDIR="$HOME/.cache/algadoc/parallel/AlgaDoc-optical"
export OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 OMP_NUM_THREADS=1
P="$HOME/.cache/algadoc/venv/bin/python3"
"$P" -B AlgaDoc-global.py --status
"$P" -B AlgaDoc-global.py --verify
"$P" -B AlgaDoc-global.py --next
```

`--verify` проверяет базовую версию stage4. Для другого среза указать после этого флага имя его каталога. `--next` создаёт новый датированный каталог без замены предыдущего. Результат отдельной финальной сборки — в `$TMPDIR/AlgaDoc-stage4/AlgaDoc-final.json`.
"""

def code_checks():
    return {str(p.relative_to(op.HERE)):digest(p.read_bytes()) for d in (op.HERE,S2,HERE) for p in sorted(d.glob('AlgaDoc-*.py'))}

def build(target=None,verify=None):
    code=code_checks()
    check(batchcheck.fingerprint()==START_HASHES,"importer_drift")
    status=queue_status()
    check_output(S3)
    check_output(S2)
    check(sum(x.stat().st_size for x in W.rglob('*') if x.is_file())<390000000,'stage4_capacity')
    with tempfile.TemporaryDirectory(prefix='AlgaDoc-check-',dir=W) as work:
        root=Path(work)
        dest=root/batchcheck.source_dir()
        if verify:
            check_output(verify)
            old=read(verify/AUDIT)
            source=W/old['station_snapshot']
            check(digest(source.read_bytes())==old['station_sha256'],'station_copy')
            op.atomic(dest/'AlgaDoc-MIT.txt',(verify/'AlgaDoc-MIT.txt').read_bytes())
        else:
            source=station_snapshot(dest)
        h,links,a=candidate(root,source,verify)
        tests=quality()
        checks=manifest(dest)
        compat=batchcheck.run(root,h,links)
        if not verify:
            for name,sha in a['hydrology']['sources'].items():
                check(digest((s.DATA/name).read_bytes())==sha,'hydrology_input_changed')
            for kind,k in [('levels','9'),('depths','10')]:
                check(compat['context']['optical_overlap'][kind]==a['hydrology']['intersecting_ids'][k],'batch_hydrology')
        print('quality',tests['passed'],'batch',compat['batch'],flush=True)
        check(code_checks()==code and START_HASHES==batchcheck.fingerprint(),'code changed during verification')
        if verify:
            print('Verified',verify,flush=True)
            return verify
        if target is None:target=HERE/('AlgaDoc-'+s.now().strftime('%Y%m%dT%H%M%SZ'))
        check(not (target/SUMS).exists(),'immutable_slice')
        status=queue_status()
        save(dest/GLOB,dict(tests=tests,compatibility=compat,worker=status,code=code))
        op.atomic(dest/'AlgaDoc-handoff.md',handoff(a,compat,tests,status,h,checks).encode())
        checks=manifest(dest)
        check_output(dest)
        if target==HERE:
            for name in [*checks,SUMS]:
                op.atomic(target/name,(dest/name).read_bytes())
        else:
            check(target.parent==HERE and not target.exists(),'new_folder_only')
            dest.replace(target)
        check_output(target)
        print('Verified release',target,checks[SENSOR],flush=True)
        return target

def cli():
    parser=argparse.ArgumentParser(description=__doc__)
    group=parser.add_mutually_exclusive_group(required=True)
    group.add_argument('--first',action='store_true')
    group.add_argument('--next',action='store_true')
    group.add_argument('--final',action='store_true')
    group.add_argument('--status',action='store_true')
    group.add_argument('--verify',nargs='?',const='.')
    args=parser.parse_args()
    sys.addaudithook(guard)
    if args.status:
        st=queue_status()
        marker=W/'AlgaDoc-final.json'
        print({k:v for k,v in st.items() if k not in ('station_jobs','transfer')})
        if marker.exists():print(read(marker))
    elif args.verify:
        p=(HERE/args.verify).resolve()
        check(p.is_relative_to(HERE),'unrecognized_slice')
        build(verify=p)
    elif args.final:build(target=HERE/'AlgaDoc-final')
    else:build(HERE if args.first else None)

if __name__=='__main__':cli()
