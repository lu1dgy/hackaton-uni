import json,csv,math,collections
from pathlib import Path
root=Path(__file__).resolve().parent
data=json.loads((root/'species.json').read_text('utf8'))
assert len(data)==len({r['code'] for r in data})==89
fields='cell_diameter cell_length cell_width colony_diameter filament_width filament_length'.split()
titles=['Ø клетки','Длина клетки','Ширина клетки','Ø колонии','Ширина нити или цепочки','Длина нити или цепочки']
totals=collections.Counter()
rows=[]
for r in data:
    code=r['code']
    assert r['shape_ru'].strip() and code==r['taxon_id']
    dims=[];missing=[]
    for f,title in zip(fields,titles):
        s=r[f+'_status']
        x,y=(r[f+'_'+k+'_um'] for k in ('min','max'))
        if s in ('no_data','not_applicable'):
            assert x is None and y is None
            if s=='no_data':
                missing.append(title)
                totals[title]+=1
            dims.append('нет данных' if s=='no_data' else 'н/п')
        else:
            assert all(math.isfinite(v) and v>0 for v in (x,y) if v is not None)
            assert (x is None)==s.endswith('upper_bound') and (y is None)==s.endswith('lower_bound')
            assert x is None or y is None or x<=y
            assert r[f+'_source_id'] and r['size_source_urls']
            totals['filled']+=1
            dims.append((f'до {y:g}' if x is None else f'от {x:g}' if y is None else f'{x:g}' if x==y else f'{x:g}–{y:g}')+' · '+s+' · '+r[f+'_source_id'])
    rows.append([code,r['scientific_name'],r['shape_ru'],*dims,len(missing),', '.join(missing),r['aggregation_notes_ru'],r['morphometry_context_ru'],r['size_source_urls']])
print(totals)
for name,subset in [('AlgaDoc-89',rows),('AlgaDoc-22',[a for a in rows if a[9]])]:
    with (root/(name+'.csv')).open('w',encoding='utf-8-sig',newline='') as out:
        writer=csv.writer(out,delimiter=';')
        writer.writerow(['Код','Таксон','Форма']+[t+' (мкм, статус, источник)' for t in titles]+['Пропусков','Какие размеры отсутствуют','Агрегация','Контекст источника','Ссылки на размеры'])
        writer.writerows(subset)
print(len(subset),sum(a[9] for a in subset))
for a in subset:print(a[0],a[1],a[10])
