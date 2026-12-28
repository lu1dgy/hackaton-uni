"""Refresh station coverage, frozen checksums and transfer status independently of the worker."""
import importlib
import datetime as dt
import json
import gzip
from pathlib import Path
import sys
sys.dont_write_bytecode=True
series=importlib.import_module('AlgaDoc-series')
c=importlib.import_module('AlgaDoc-campaign')
s,op,q=series.s,series.op,series.q
H=s.HERE
W=s.WORK


def report():
    a=c.read(series.AUDIT)
    h=json.loads(gzip.decompress(series.DEST.read_bytes()))
    out=c.read(c.BRIDGE) if c.BRIDGE.is_file() else {}
    plan=c.read(c.PLAN)
    budget=c.read(c.TRAFFIC) if c.TRAFFIC.is_file() else {}
    targets=[]
    for i in plan['order']:
        key=str(i)
        state=plan['state'].get(key,{})
        target=plan['targets'][key]
        searches=state.get('search',{})
        targets.append(dict(hydrolakes=i,country=target['country'],source=target['dataset'],
                            gap_dates=len(target['dates']),status=state.get('completed',[]),
                            found=state.get('good',{}),rejected=state.get('bad',{}),
                            reason=state.get('gap'),errors=state.get('errors',[]),
                            windows={k:dict(matched=z['matched'],returned=z['returned'],
                                     eligible=len(z['accepted']),excluded=z['excluded'])for k,z in searches.items()}))
    report=dict(updated=s.now().isoformat(),transfer=out,budget=budget,targets=targets,
                as_of=h['as_of'],history_snapshot_utc=h['snapshot_utc'],before_sha256=a['comparison']['sha256'],
                plan_sha256=op.digest(c.PLAN.read_bytes()),station_input_sha256=plan['stations_sha256'])
    op.save(H/'AlgaDoc-campaign-audit.json',report)
    checksums={str(p.relative_to(H)):op.digest(p.read_bytes()) for p in sorted(H.rglob('AlgaDoc-*'))
               if p.is_file() and p.name!='AlgaDoc-checksums.json'}
    for k,v in a['hashes'].items():
        if k!='optical_series.py':
            op.check(checksums[k]==v,'different_release')
    op.save(H/'AlgaDoc-checksums.json',checksums)
    old=c.read(q.PLAN)
    field=a['station_audit']
    stats=h['stats']
    previous=a['comparison']
    stage=a['campaign']
    measured=sum(stage.values())
    countries={l['country'] for l in h['lakes'] if l['days']}
    def summary(k,label):
        z=a[k]
        return f"| {label} | {z['pairs']} | {z['field_ids']} | {z['stations']} | {z['lakes']} | {z['lake_days']} | {z['valid_center']} | {z['gap_pairs']} | {z['all_four']} |"
    auto=out.get('auto_status','unknown')
    status={'paused':'штатно приостановлена','restarted':'возобновлена','running':'работает','finished':'завершена'}
    before=out.get('auto_spend',{})
    remaining=max(0,c.AUTO_CAP-before.get('charged',0))
    detail=[]
    for i,n in stage.items():
        l=next(z for z in h['lakes']if str(z['hydrolakes'])==i)
        r=l['days']
        met=' / '.join(str(sum(v[k] is not None for v in r))for k in series.KEYS)
        detail.append(f"| {i} | {l['name'] or '—'} | {l['country']} | {n} | {r[0]['date']} … {r[-1]['date']} | {100*min(x['coverage']for x in r):.1f}–{100*max(x['coverage']for x in r):.1f} | {met} |")
    header=f"""# AlgaDoc · второй этап, полевые пробы и спутниковая оптика

**Для интеграции сейчас** — `AlgaDoc-stage2/AlgaDoc-optical-history.json.gz` вместо входа v1 и отдельно `AlgaDoc-stage2/AlgaDoc-optical-stations.csv.gz`. Не складывать с v1. Контрольные суммы — `AlgaDoc-stage2/AlgaDoc-checksums.json`. Проверено восемью тестами, включая пересборку всех {measured} новых озеро-дней из локальных блоков COG, сверку точек и импорт в памяти.

**Текущий пакет** — {status.get(out.get('campaign_status'),out.get('campaign_status','—'))}, PID полевого процесса {out.get('worker','—')}. После его завершения предусмотрен автоматический возврат auto-ndci9. Статус на момент отчёта — {status.get(auto,auto)}. Не запускать второй сетевой процесс. Однократная проверка и включение поздних результатов после завершения из корня проекта

```bash
export PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
export TMPDIR="$HOME/.cache/algadoc/parallel/AlgaDoc-optical" PYTHONPATH="$HOME/.cache/algadoc/research/deps"
W="$TMPDIR/AlgaDoc-stage2"
P="$HOME/.cache/algadoc/venv/bin/python3"
cd tasks/AlgaDoc-optical/AlgaDoc-stage2
cat "$W/AlgaDoc-transfer-status.json"
tail -5 "$W/AlgaDoc-campaign.log"
tail -5 "$W/AlgaDoc-resumed.log"
"$P" -B AlgaDoc-series.py && "$P" -B -W ignore::PendingDeprecationWarning AlgaDoc-regression.py && "$P" -B AlgaDoc-report.py
```

Для подтверждения возобновления смотреть `auto_status=restarted`, процесс с указанным `auto_pid`, журнал возобновления и рост счётчика `$TMPDIR/AlgaDoc-transfer.json`. Состояние `paused` при активном полевом сборе штатное. Срез ниже не включает более поздние кадры до их пересборки и проверки.

**Проверенный кандидат на {a['snapshot_utc']}.** Архив первой версии и прежний каталог `export/` не менялись. Все новые результаты находятся в `tasks/AlgaDoc-optical/AlgaDoc-stage2/`. Последняя фактическая съёмка {stats['last']}, первая {stats['first']}. Дата выпуска по UTC и дата снимка разделены.

| Показатель | Первая версия | Второй этап | Прирост |
|---|---:|---:|---:|
| Озёра с измерениями | {previous['initial']['lakes']} | {stats['lakes']} | +{previous['additional_lakes']} |
| Уникальные пары «озеро, дата» | {previous['initial']['lake_days']} | {stats['lake_days']} | +{previous['additional_days']} |
| Уникальные даты | {previous['initial']['dates']} | {stats['dates']} | +{stats['dates']-previous['initial']['dates']} |
"""
    for k,label in zip(series.KEYS,['Изменение NDCI за сутки','Отклонение от сезонной медианы','Пространственный разброс','Доля сопоставимой площади с ростом']):
        header+=f"| {label} | {previous['initial']['metrics'][k]} | {stats['metrics'][k]} | {previous['increments'][k]:+} |\n"
    header+=f"""
Водоёмы из {len(countries)} стран по атрибуту HydroLAKES. Все четыре метрики рассчитаны для {a['all_four']} озеро-дней. Вклад новой выборки по датам станций — {measured} озеро-дней на {len(stage)} водоёмах. Остальной прирост дали новые файлы в действующих кэшах. Прежние дни, сцены, исходные значения и покрытия проверены. При добавлении ранних дат пересчитано значений в старых строках — {len(previous['recomputed_after_backfill'])}. Изменения сохранены по ID, дате и метрике в `AlgaDoc-series-audit.json`. Для исторической проверки без достоверного времени публикации новые сведения задним числом использовать нельзя.

## Связь с пробами хлорофилла

| Критерий | Строк | Уникальных проб | Станций и точек | Озёр | Спутниковых озеро-дней | Валидный центр ячейки | Без GLCD и OLCI ±1 | Все 4 метрики |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
{summary('same_day','Тот же местный день')}
{summary('linked','±1 местный день включительно')}
{summary('within_24h','Подтверждено ≤24 ч по времени')}
{summary('strict_pre_sample','Съёмка в прошлые сутки UTC или ранее, продукт доступен к пробе')}

Флаг `all_scenes_within_24h` рассчитан до округления. `strict_pre_sample` требует известного времени отбора и публикации всех спутниковых входов. Применён явно заданный сдвиг времени пробы, для WQP — присланные коды поясов. Для Австралии без смещения использован Australia/Sydney для станций ACT. Выборка станций зафиксирована до появления дополнительных срезов AlgaDoc-field. Для сопоставленных строк доступность метрик 2–5 по порядку составляет {' / '.join(str(a['paired_metrics'][k])for k in series.KEYS)}.

В `AlgaDoc-optical-stations.csv.gz` одна строка на уникальную комбинацию `dataset + field_id + hydrolakes + satellite_date_utc`. Местная дата каждого спутникового тайла из STAC сверяется с датой отбора. При разнице ровно в один календарный день возможен интервал свыше суток. В третьей строке таблицы учитываются только пробы с известным временем, для которых **все** участвующие тайлы отстоят максимум на 24 ч. При отсутствии времени сохраняется только календарная связь. Направление интервала — спутник минус проба. Знак плюс означает более позднюю съёмку. Время появления обоих продуктов часто неизвестно. `earliest_known_joint_utc` оставляется пустым при неполных сведениях. Данные предназначены для ретроспективного сопоставления. Не использовать будущие сцены и следующие сутки как вход прогноза на момент отбора.

Проверены HydroLAKES ID и вхождение координат в полигон с учётом островов. `grid_ndci` — измерение в центре содержащей станцию ячейки, только если центр лежит внутри маски и пригоден на данной сцене. Дистанция до центра, строка и столбец с нуля указаны явно. Поиска ближайшего пригодного пикселя нет. `lake_ndci_median` и четыре метрики относятся к полигону. NDCI безразмерен. Полевой хлорофилл в мкг/л, методы и глубины отбора различаются. Пробы внутри одного озеро-дня, повторные глубины, приборы и парные соседние даты зависимы. Совпадение не доказывает качество калибровки или прогноза.

Снимок станций {field['snapshot_utc']}. Входных записей {field['rows']}, водоёмов {field['lakes']}, озеро-дней {field['field_days']}. У {field['gap_lake_days']} озеро-дней в просмотренных продуктах нет ни GLCD, ни OLCI ±1 день. Это отсутствие записей в локальных архивах, а не вывод об отсутствии съёмки. Проверены AlgaDoc-field, [Water Quality Portal](https://www.waterqualitydata.us/) через AlgaDoc-stations.zip, AlgaDoc-measurements.zip, AlgaDoc-GLCD.zip, привязки AlgaDoc-field/AlgaDoc-matches.csv.gz и {field['olci_cache_files']} доступных файлов OLCI за период. В `AlgaDoc-station-priority.csv.gz` приведено покрытие по ID. Для WQP в общих результатах оставлены ссылки на локальные идентификаторы без концентраций. Строки вне согласованного списка лицензий и географий отложены. Участки отобраны по числу независимых станций, датам, доступности геометрии и географии без отбора по значению хлорофилла.

| ID | Озеро | Страна | Дней | Интервал | Охват, % | Метрики 2 / 3 / 4 / 5 |
|---:|---|---|---:|---|---:|---|
{chr(10).join(detail)}

## Совместимость и передача

- Входной кандидат `AlgaDoc-stage2/AlgaDoc-optical-history.json.gz`, SHA-256 `{a['hashes'][series.DEST.name]}`. JSON той же схемы. Новый срез включает предыдущий. При интеграции основной чат может заменить входной файл в родительской папке атомарно и выполнить `python3 -B -m modules.outlook.optical_series` из корня. Сложение двух архивов даст дубли. Фактическая запись в основной код или данные здесь не выполнялась.
- Проверен настоящий `modules/outlook/optical_series.py` с перехватом записи в память и сравнением всех импортированных строк, SHA-256 импортёра `{a['hashes']['optical_series.py']}`. Для импорта нужны локальные файлы исходных кэшей. Прошли пересчёт всех четырёх метрик по маскам и сверка дат. В `AlgaDoc-stage2/export/` сохранены отдельные файлы spatial для локального сбора. Покрытие, сетка и источники остаются в истории. Историческая сцена не является текущим наблюдением.
- Таблица станций `AlgaDoc-stage2/AlgaDoc-optical-stations.csv.gz`, SHA-256 `{a['hashes'][series.PAIRS.name]}`. Импортёр спутниковых рядов эту отдельную таблицу не потребляет. Подключать по ID и датам без переноса концентрации со станции на весь водоём. Контрольные суммы всех файлов второго этапа — в `AlgaDoc-checksums.json`.
- Источник новых кадров — [Earth Search Sentinel-2 L2A](https://earth-search.aws.element84.com/v1/search?collections=sentinel-2-c1-l2a&limit=1). Учитываются SCL=6, облачность тайла ≤85%, ухудшение MSI ≤0,05%, положительные отражения B03/B04/B05 ниже 0,4 с поправками STAC, минимум 20 ячеек и 10% площади. За датами сравнения сохраняются исходные сетки, контрольные суммы и требования первого этапа.

## Статус сборов

Основная очередь auto-ndci9 — {status.get(auto,auto)}. Исходный план сохранён, SHA-256 снимка очереди `{out.get('suspended_sha256','—')}`, упорядоченного списка ID `{out.get('saved_order','—')}`. На передаче оставалось {remaining/1e6:.3f} МБ исходного бюджета. У этой очереди до передачи были ошибки соединения на ID 15892 и 14. Состояния сохранены. Новые записи журнала возобновлённого процесса — `~/.cache/algadoc/parallel/AlgaDoc-optical/AlgaDoc-stage2/AlgaDoc-resumed.log`.

Полевая очередь — {status.get(out.get('campaign_status'),out.get('campaign_status','—'))}. Один сетевой работник под общей блокировкой. Получено учтённых тел ответов {budget.get('received',0)/1e6:.3f} МБ, списано с учётом резерва {budget.get('charged',0)/1e6:.3f} МБ. Лимит серии 250 МБ из допустимого 1 ГБ. Исключены 19 озёр atlas, существующие сетки и первые 110 заданий auto-ndci9. В `AlgaDoc-campaign-audit.json` записаны причины пропусков, география, даты и статус. Команда автоматического возврата — `AlgaDoc-queue.py run --limit 100 --recent 5 --years 3 --max-degraded 0.05 --mb 575`, с сохранением израсходованной части бюджета.

Проверка без сети из корня проекта

```bash
export PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
export TMPDIR="$HOME/.cache/algadoc/parallel/AlgaDoc-optical"
P="$HOME/.cache/algadoc/venv/bin/python3"
cd tasks/AlgaDoc-optical/AlgaDoc-stage2
"$P" -B AlgaDoc-series.py --verify
```

Для обновления из уже полученных кадров выполнить `"$P" -B AlgaDoc-series.py`, затем `"$P" -B AlgaDoc-report.py`. Использовались `AlgaDoc-stations.py` для заморозки станций и `AlgaDoc-campaign.py --plan 15` для отбора целей. Команда полевого сбора `AlgaDoc-campaign.py --takeover --mb 250` выполнена при согласованной разовой передаче слота. Для проверки не повторять сетевой запуск и не перезаписывать снимок станций.

---

## Зафиксированная первая версия

"""
    op.atomic(op.HERE/'AlgaDoc-handoff.md',(header+(op.CACHE/'AlgaDoc-handoff-v1.md').read_text()).encode())
    print(a['stats'],a['linked'],auto,out.get('campaign_status'))


if __name__=='__main__':report()
