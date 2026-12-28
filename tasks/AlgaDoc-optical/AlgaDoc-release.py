"""Build and test a frozen AlgaDoc release. Keep handoff up to date without shared writes."""
import argparse
from collections import Counter
import datetime as dt
import gzip
import importlib
import json
import os
import subprocess
import sys

sys.dont_write_bytecode=True
op=importlib.import_module('AlgaDoc-optical')
verify=importlib.import_module('AlgaDoc-verify')
q=verify.queue
CACHE,HERE=op.CACHE,op.HERE


def handoff(a, log):
    stats=a['stats']
    days=[r for l in a['lakes'] for r in l['days']]
    new=[l for l in a['lakes'] if l['grid_validation']=='recorded' and l['days']]
    newdays=sum(len(l['days']) for l in new)
    complete=[(l['hydrolakes'],r['date']) for l in a['lakes'] for r in l['days'] if all(r[k] is not None for k in verify.KEYS)]
    exports=[l['hydrolakes'] for l in new if (verify.OUTPUT/f"AlgaDoc-spatial-{l['hydrolakes']}.json").exists()]
    missing=Counter(reason for r in days for reason in r['gaps'].values())
    mapped=[i for i in exports if 'recent' in json.loads((verify.OUTPUT/f'AlgaDoc-spatial-{i}.json').read_bytes())]
    outside=[l['hydrolakes'] for l in new if l['hydrolakes'] not in q.candidates(q.INDEX,op.DAY(a['as_of']))]
    net=json.loads(q.transport.LEDGER.read_bytes())
    plan=json.loads(q.PLAN.read_bytes())
    jobs={k:v for k,v in plan['state'].items() if 'periods' in v or 'error' in v}
    initial=CACHE/'AlgaDoc-queue-initial.json'
    origin=json.loads(initial.read_bytes()) if initial.exists() else plan
    extra_ids=[l['hydrolakes'] for l in new if 'lat' not in origin['targets'].get(str(l['hydrolakes']),{}) and
               l['hydrolakes'] not in origin['excluded']]
    snapshots=[dict(indexed=x['indexed'],csv_sha256=x['csv_sha256'],eligible=len(x['order']),
                    from_csv={str(l['hydrolakes']):'lat' in x['targets'].get(str(l['hydrolakes']),{}) for l in new})
               for x in (origin,plan)]
    previous=HERE/'AlgaDoc-coverage.json'
    if previous.exists():
        saved=json.loads(previous.read_bytes())
        if saved['as_of']==a['as_of']:
            jobs={**saved['jobs'],**jobs}
    summary=dict(as_of=a['as_of'],history_sha256=op.digest(op.DEST.read_bytes()),
                 collection=a['collection'],new_lake_days=newdays,metrics=stats['metrics'],
                 all_four=len(complete),gaps=missing,transfer=net,coverage_ids=exports,recent_map_ids=mapped,unindexed=outside,
                 reserved=sorted(q.RESERVED),jobs=jobs,index_snapshots=snapshots,
                 outside_initial_index=extra_ids,
                 first_attempt={k:v for k,v in origin['state'].items() if 'periods' in v or 'error' in v})
    op.save(previous,summary)
    tested=next(s for s in log.splitlines() if s.startswith('Ran ')).split()[1]
    details=[]
    for l in new:
        last=l['days'][-1]
        def fmt(x):
            return '—' if x is None else str(x)
        measurements=' | '.join(fmt(last[k]) for k in verify.KEYS)
        supports=' / '.join(f"{last['support'][k][1]*100:.2f}" for k in ('change','season','recent'))
        details.append(f"| {l['hydrolakes']} | {last['date']} | {100*last['coverage']:.2f} | {measurements} | {supports} |")
    table=[]
    for l in a['lakes']:
        rows=l['days']
        cover=[r['coverage']*100 for r in rows]
        span=rows[0]['date']+' … '+rows[-1]['date'] if rows else 'нет кадров'
        bounds=f'{min(cover):.1f}–{max(cover):.1f}' if rows else '—'
        counts=' / '.join(str(sum(r[k] is not None for r in rows)) for k in verify.KEYS)
        table.append(f"| {l['hydrolakes']} | {l['name'] or '—'} | {l['country']} | {span} | {len(rows)} | {bounds} | {counts} |")
    m=stats['metrics']
    def ids(items):
        return ', '.join(str(i) for i in items) or 'нет'
    msg=f"""# AlgaDoc · история спутниковой оптики

Срез наблюдений по {a['as_of']} UTC включительно. Архив `tasks/AlgaDoc-optical/AlgaDoc-optical-history.json.gz` объединяет данные за период {stats['first']} … {stats['last']}.

| Показатель | Количество |
|---|---:|
| Уникальные пары «озеро, день» | **{stats['lake_days']}** |
| Водоёмы с измерениями | **{stats['lakes']}** |
| Календарные даты | {stats['dates']} |
| Страны по атрибуту HydroLAKES | {len(set(l['country'] for l in a['lakes'] if l['days']))} |
| Пригодные пары из общего кэша | {stats['lake_days']-newdays} |
| Новые пары из собственной очереди | {newdays} |
| Новые водоёмы | {len(new)} |
| Пары со всеми четырьмя метриками | {len(complete)} |
| Водоёмы со всеми четырьмя метриками | {len(set(i for i,d in complete))} |

ID вне первого индекса ({origin['indexed']} водоёмов) — {ids(extra_ids)}. ID вне текущего CSV на момент проверки — {ids(outside)}. SHA-256 исходных CSV и членство в каждом плане записаны в `AlgaDoc-coverage.json`. Список обновляется независимо от этой работы.

## Подключение

- Основной импортёр `modules/outlook/optical_series.py` читает именно этот gzip по относительному пути из проекта, с проверкой исходников в локальном кэше. Импорт в общие файлы остаётся за основным чатом. Входной JSON имеет схему `AlgaDoc-optical-history/1`. В массиве `lakes` ключ `hydrolakes` целочисленный, в `days` поле `date` — календарный день UTC. Соединять по обоим ключам.
- Только новые файлы для импорта в `modules/outlook/data/` лежат в `tasks/AlgaDoc-optical/export/AlgaDoc-spatial-<id>.json`. Проверены ID **{ids(exports)}**. Формат `spatial.reduce_frames` с `optical`, `seasonal` и пустым `thermal`. Карта `recent.map` доступна для ID **{ids(mapped)}**. Для остальных причина пропуска указана в `gaps`, размеры выборок в `support`. При интеграции сохранить существующие тепловые данные и более свежие карты. Новые исходные кадры хранятся локально в объекте с ключом `frame`, старые — в списках. Проверенная версия импортёра поддерживает оба формата и сама пересчитывает карты. Копии в `export/` пригодны для отдельной сверки.
- Это разреженный архив измерений по сетке внутри полигона. Дата снимка и дата извлечения различаются. Не переносить старые значения на сегодняшний день. Перед использованием в прогнозе требуются `date` строго до даты выпуска и `comparisons_created` не позже точного момента выпуска. У старого кэша время появления сцен в каталоге неизвестно (null), поэтому для строгой исторической проверки доступности его следует исключать. Для новых данных `catalog_created` — последняя отметка создания входных STAC-записей за день, `comparisons_created` учитывает и все даты сравнений. Эти отметки не доказывают доступность сервиса в конкретный момент прошлого. Для строгой выборки предусмотрена функция `observed_before(lake, issued_at)` в `AlgaDoc-optical.py`, дата выпуска передаётся как datetime с часовым поясом.
- Статус запросов, причины исключения сцен, параметры, бюджет и SHA-256 набора — в `AlgaDoc-coverage.json`. Даты с отсутствующим наблюдением не заполняются. Наличие невыбранных сцен в каталоге возможно. Нет оценки выигрыша модели, идентификации таксонов, токсичности или подтверждения цветения.

## Что рассчитано

| № | Поле | Пар с числом | Определение |
|---|---|---:|---|
| 2 | `change_per_day` | {m['change_per_day']} | Медиана парных разностей NDCI с ближайшим предыдущим пригодным кадром за 45 дней, делённая на фактический `change_days`. |
| 3 | `season_delta_median` | {m['season_delta_median']} | Медиана отклонений по ячейкам от медианы прошлых сезонов. На ячейку нужны минимум два из трёх окон ±30 дней вокруг предыдущих годовщин, внутри каждого своя медиана. Даты сгруппированы по годовщинам в `season_dates`. |
| 4 | `sd` | {m['sd']} | Стандартное отклонение NDCI по пригодным ячейкам, ddof=0. |
| 5 | `recent_fraction` | {m['recent_fraction']} | Доля сопоставимой площади с ростом NDCI ≥0.05 относительно медианы минимум двух предыдущих дат в ячейке за 45 дней. Даты в `recent_dates`. |

`coverage` — доля обследованной площади, `cells` — число пригодных ячеек, `support.change`, `support.season`, `support.recent` — пары [число общих ячеек, доля площади всего озера]. Минимум 20 ячеек и 10% площади, веса cos(широта). Медианы и SD по ячейкам, доли по площади. Порог роста 0.05 принят из spatial.py и не является универсальным биологическим порогом. Пропуск — null с причиной в `gaps`. По метрикам нет предыдущего дня в окне в {missing['no_previous_45d']} случаях, нет двух сезонов в {missing['under_two_prior_seasons']}, нет двух прошлых дат в {missing['under_two_prior_dates_45d']}, мала общая площадь в {missing['low_common_area']}, мало общих ячеек в {missing['few_common_cells']}. Зарегистрировано проблем чтения или валидации кадров в `issues` — {stats['issues']}.

| ID | Водоём | Страна HydroLAKES | Интервал с пропусками | Дней | Охват, % | № 2 / 3 / 4 / 5 |
|---:|---|---|---|---:|---:|---|
{chr(10).join(table)}

## Последний проверенный снимок каждого нового водоёма

| ID | Дата UTC | Покрытие, % | ΔNDCI/сут | Δ к сезону | SD | Доля с ростом | Сопоставимо для № 2 / 3 / 5, % озера |
|---:|---|---:|---:|---:|---:|---:|---|
{chr(10).join(details)}

Доля с ростом дана от 0 до 1 для сопоставимой части. Прочерк означает пропуск. Например, у Wivenhoe за 24 и 26 декабря 2026 года совпадают 360 ячеек (8,23% площади). Между этими снимками расчёт № 2 недоступен, хотя в отдельности оба проходят порог покрытия. Для расчёта № 5 на 26 декабря общая площадь составляет 9,48%, поэтому карта пропущена. Все четыре метрики доступны на 14 и 24 декабря.

## Источники и ограничения

[HydroLAKES](https://www.hydrosheds.org/products/hydrolakes) через [ArcGIS]({a['polygon_source']}) и [Earth Search Sentinel-2 L2A]({a['stac']}?collections=sentinel-2-c1-l2a&limit=1). Для старого кэша `frame*_s2`, `frame*_<год>`, `ndci/*` приняты исходные маски `spatial.py`. Снимки Landsat исключены. Проверены ID, кольца, координаты, приблизительная площадь растеризованного контура, длина векторов, совпадение масок, площадь по весам, даты и соответствие плиткам MGRS. Связь старой сетки с `p<ID>` реконструирована, исходного отпечатка нет. Перестановку ячеек внутри одной плитки старого кэша эти проверки полностью не исключают. Все источники и отпечатки в `inputs_sha256`, `source`, `polygon` и `scenes`.

Для новых сцен индекс NDCI = (B05−B04)/(B05+B04), коэффициенты и смещения из STAC, пригодны ячейки SCL=6 с положительными B03, B04 и B05 ниже 0.4. Облачность сцены ≤85%. В первом запуске допущены только сцены с нулевой деградацией MSI. Настраиваемая граница для повторной проверки — до 0,05% на всю плитку, фактический максимум по входным плиткам дня в `max_tile_degraded_pct`. Это показатель плитки, местоположение повреждённых данных из него не следует. Проверки SCL, отражения, сетки и покрытия одинаковы. Используется нативный SCL 20 м и согласованные уровни детальности COG для отражения, разрешение в `reflectance_m`. Возможны смешанные пиксели у берегов. Отличие от старого ресэмплинга `spatial.band` следует учитывать при сравнении разных озёр. Внутри одного ряда сетка, метод и разрешение фиксированы. Пропуски не интерполируются. Большие озёра могут быть обследованы частично. Пересечение линии перемены дат и слишком малые полигоны отклоняются функцией сетки. Сырые фрагменты остаются в локальном кэше.

## Проверка и воспроизведение

Выполнено {tested} тестов, включая пробный запуск основного импортёра с сохранением результатов только в памяти, независимый пересчёт по маскам всех {stats['lake_days']} пар, сверку последних значений и масок карт с `spatial.reduce_frames`, пересчёт без будущих наблюдений, окно декабря и января, возобновление завершённого задания без сети, повторное чтение блоков COG для {newdays} новых пар без сети. Зафиксирован SHA-256 gzip `{summary['history_sha256']}`. Команды из корня проекта

```bash
export PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
export TMPDIR="$HOME/.cache/algadoc/parallel/AlgaDoc-optical"
mkdir -p "$TMPDIR"
P="$HOME/.cache/algadoc/venv/bin/python3"
cd tasks/AlgaDoc-optical
"$P" -B AlgaDoc-optical.py --as-of {a['as_of']} --verify
"$P" -B -W ignore::PendingDeprecationWarning AlgaDoc-tests.py
"$P" -B AlgaDoc-verify.py --export
```

Проверка `--verify` воспроизводит зафиксированные входы даже при появлении новых файлов в исследовательском кэше. Обновление истории из всех доступных кэшей, экспорт, тесты и атомарная запись отчёта выполняются командой `"$P" -B AlgaDoc-release.py --as-of {a['as_of']}`.

## Локальная очередь

В `~/.cache/algadoc/parallel/AlgaDoc-optical/` находятся `AlgaDoc-queue.json`, `AlgaDoc-transfer.json`, локальные API-ответы, блоки и кадры. Прочитано {plan['indexed']} строк индекса, в плане {len(plan['order'])} уникальных ID с учётом отдельно указанных. 19 ID двух процессов atlas исключены из сетевой очереди, их уже сохранённые кадры используются только для чтения. В показанных запусках дополнительно исключались чужие готовые карты и ранее собранные полигоны. В итоговой версии уже имеющиеся снимки по-прежнему исключаются, а один только полигон без снимков позволяет запланировать сбор и используется повторно. Импорт собственных промежуточных карт не блокирует их дополнение. Один работник под файловой блокировкой, резерв трафика до запроса. На момент проверки получено {net['received']/1e6:.3f} МБ тел ответов, с резервом списано {net['charged']/1e6:.3f} МБ из внутреннего лимита 665 МБ. Общая граница задачи 700 МБ. Временные и сырые файлы за пределами каталога проекта.

Команда `plan` заменяет план, оставляя кэш и счётчик. Повтор `run` с теми же параметрами продолжает сохранённый план, использует завершённые дни и блоки. `--retry` повторяет ошибочные задания. Без явных ID планируется весь CSV. Приоритет отдан свежим фактическим датам других источников из CSV и разным географическим ячейкам 20° × 30°. Даты прогноза не участвуют. Явные ID идут первыми, включая ID вне CSV. В каждом окне рассматриваются до 60 сцен каталога и до шести плиток в день. Даты для недавнего окна перебираются от новых к старым, для архивных окон — по близости к годовщине. Начальная команда сбора

```bash
"$P" -B AlgaDoc-queue.py plan --as-of {a['as_of']} --ids 9639 15892 15523 1694 14555 10645 15728 1591 --include-csv
"$P" -B AlgaDoc-queue.py run --limit 3 --recent 4 --years 2 --mb 135
```
"""
    msg+='''
Повторный запуск после проверки первого этапа

```bash
"$P" -B AlgaDoc-queue.py plan --as-of 2026-12-27 --ids 1660 15892 15523 --include-csv
"$P" -B AlgaDoc-queue.py run --limit 3 --recent 3 --years 2 --max-degraded 0.05 --mb 180
```

ID 1660 (Wivenhoe, Австралия) выбран за пределами исходного индекса. На первом этапе для ID 15892 ни одна из 13 сцен не прошла требование строго нулевой деградации по всей плитке. На втором этапе допустимы до 0,05% при сохранении всех местных проверок. Для 15523 повторно используются уже сохранённые кадры. Поиск на первом этапе был приостановлен при появлении в каталоге основной программы ранее импортированного результата самой очереди. Теперь проверяется происхождение карты, запрет на 19 ID atlas сохраняется.

В том же плане для Wivenhoe расширено число недавних дат и запрошен третий предыдущий сезон. Порог минимальной общей площади не снижался.

```bash
"$P" -B AlgaDoc-queue.py run --limit 1 --recent 5 --years 3 --max-degraded 0.05 --mb 65
```

При чтении блока архивного снимка соединение прервалось по таймауту. Повтор выполнен в той же очереди с сохранёнными датами и блоками

```bash
"$P" -B AlgaDoc-queue.py run --limit 1 --recent 5 --years 3 --max-degraded 0.05 --mb 65 --retry
```

Сетевые команды описывают выполненный сбор. При живом повторе каталог и список исключений могут измениться. Для точного воспроизведения данных используйте зафиксированные файлы и команду с `--verify`. Лимит по трафику действует суммарно по запускам. Для приостановки работника можно создать в собственном кэше файл `AlgaDoc-pause`. Для возобновления убрать его и повторить последнюю команду `run`.
'''
    op.atomic(HERE/'AlgaDoc-handoff.md',msg.encode())


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--as-of',type=op.DAY,required=True)
    args=p.parse_args()
    op.check(args.as_of<=op.spatial.utc(),'future_cutoff')
    obj=op.compile_history(args.as_of)
    op.check(obj['stats']['lake_days']>0,'empty')
    if op.DEST.exists():
        old=json.loads(gzip.decompress(op.DEST.read_bytes()))
        if old['as_of']==obj['as_of']:
            frozen={(l['hydrolakes'],r['date']) for l in old['lakes'] for r in l['days']}
            now={(l['hydrolakes'],r['date']) for l in obj['lakes'] for r in l['days']}
            op.check(frozen<=now,'input_disappeared_during_refresh')
    verify.verify(obj,export=True)
    op.save(op.DEST,obj)
    run=subprocess.run([sys.executable,'-B','-W','ignore::PendingDeprecationWarning',str(HERE/'AlgaDoc-tests.py')],
                       stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True)
    op.atomic(CACHE/'AlgaDoc-tests.log',run.stdout.encode())
    print(run.stdout)
    run.check_returncode()
    handoff(obj,run.stdout)


if __name__=='__main__':
    main()
