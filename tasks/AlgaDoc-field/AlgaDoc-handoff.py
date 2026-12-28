"""Publish a checked inventory atomically after run of AlgaDoc-check."""
import json,gzip,csv,collections,runpy
from pathlib import Path
root=Path(__file__).resolve().parent
runpy.run_path(str(root/'AlgaDoc-check.py'))
a=json.loads((root/'AlgaDoc-audit.json').read_text())
cp=json.loads((root/'AlgaDoc-compat.json').read_bytes())
px=json.loads((root/'AlgaDoc-pixel-inputs.json').read_bytes())
assert cp['field_sha256']==px['field_sha256']==a['sha256']['field.csv.gz']
assert px['matches_sha256']==a['sha256']['matches.csv.gz']
r=a['linked'];m=r['metrics'];u=a['unlinked']
over=a['overlap']
with gzip.open(root/'AlgaDoc-field.csv.gz','rt') as stream:
    rows=list(csv.DictReader(stream))
with gzip.open(root/'AlgaDoc-unlinked.csv.gz','rt') as stream:
    unlinked=collections.Counter(x['spatial_status'] for x in csv.DictReader(stream))
def num(value):return f'{value:,}'.replace(',',' ')
names={'Australia':'Австралия','China':'Китай','Finland':'Финляндия','Italy':'Италия','Switzerland':'Швейцария'}
tabs='\n'.join(f"| {names.get(c,c)} | {s['rows']} | {s['lakes']} | {s['days']} | {s['lake_days']} | {s['metrics'].get('chlorophyll',0)} | {s['first']} … {s['last']} |" for c,s in sorted(a['countries'].items()))
def overlap(key):
    b=over[key]['potential']
    return f"{key.upper()} — пробы хлорофилла-а {b['rows']}, сочетания озера и даты {b['lake_days']}, озёра {b['lakes']}. Контекстные совпадения прочих показателей — {over[key]['context']['rows']}."
text=f"""# AlgaDoc · полевые измерения

Проверенный срез для импорта. Общие файлы не изменены. Пути относительно tasks/AlgaDoc-field/. Одна строка на измерение, включая глубинные профили и точки экспедиций.

**Основной импорт.** Полный AlgaDoc-field.csv.gz заменяет предыдущий срез. Для существующего modules/outlook/field_import.py нужен именно полный файл. Число строк, прошедших проверку по правилам импортёра, — **{num(cp['passed']['rows'])}**. Они охватывают {cp['passed']['lakes']} озёр. По хлорофиллу-а — {num(cp['passed']['metrics']['chlorophyll'])}. Прирост относительно первых {num(cp['initial'])} строк — **{num(cp['accepted_new_vs_initial']['rows'])}**, включая {num(cp['accepted_new_vs_initial']['metrics'].get('chlorophyll',0))} по хлорофиллу-а. Проверено по идентификаторам, координатам и полям измерения. Фильтры действующего импортёра оставляют на проверку {cp['excluded'].get('license_review',0)} строк по лицензии. Запись в общий архив не выполнялась.

Объём AlgaDoc-field-samples.zip при сверке — {num(cp['shared_rows'])} строк. Число ещё отсутствующих записей, подходящих под фильтры, в AlgaDoc-delta.csv.gz — {num(cp['delta']['rows'])}. Не складывать полный срез с добавкой. AlgaDoc-compat.json содержит хеши использованных версий, статистику и проверку исходных колец другим способом. Если общий архив уже обновлён, повторить AlgaDoc-compat.py. Для основной интеграции можно заново запустить из корня `python3 -m modules.outlook.field_import` и `python3 -m modules.outlook.ledger` в окружении проекта. Только основной чат выполняет эти операции записи.

**AlgaDoc-field.csv.gz** за {r['first']} … {r['last']} охватывает {r['lakes']} полигонов HydroLAKES. Объём с учётом швейцарского источника — {num(r['rows'])}. Уникальные станции и точки отбора — {num(r['stations'])}, календарные даты — {r['days']}, сочетания озера и даты — {num(r['lake_days'])}. Хлорофилл-а {m['chlorophyll']}, Secchi {m['secchi']}, мутность {m['turbidity']}, температура {m['temperature']}. Распределение по годам — {', '.join(str(y)+' г. — '+str(n) for y,n in sorted(r['year'].items()))}. По хлорофиллу — {a['by_metric']['chlorophyll']['lakes']} озера, {a['by_metric']['chlorophyll']['lake_days']} сочетаний озера и даты. AlgaDoc-coverage.csv.gz содержит по каждому озеру источники, месяцы с пробами, число измерений и дат по показателям, недостающие показатели и имеющиеся спутниковые совпадения.

| Страна | Измерения | Озёра | Даты | Озеро × дата | Хлорофилл-а | Отбор |
|---|---:|---:|---:|---:|---:|---|
{tabs}

**AlgaDoc-unlinked.csv.gz** хранит исключённые из прироста измерения. Число строк — {num(u['rows'])}. Причины по строкам — {', '.join(k+' '+str(v) for k,v in sorted(unlinked.items()))}. Точное пересечение полных полигонов HydroLAKES с точками в WGS84. Проверены кольца, границы, острова, неоднозначность и расстояние до берега. Исключены точки в пределах 15 м от берега либо радиуса станции VESLA, если он больше. Ближайшее озеро не подставляется. Самокасания разрешены только в повторяющихся вершинах с сохранением полной границы и площади. Для каждой из {num(cp['checked_points'])} привязанных точек также проверены исходные кольца двумя способами, включая подсчёт пересечений луча.

### Спутниковые совпадения

AlgaDoc-matches.csv.gz связывает id с реальными датированными рядами из modules/outlook/data/AlgaDoc-measurements.zip по hylak_id и date, без временного окна. AlgaDoc-potential.csv содержит по одной строке на спутниковый продукт, озеро и дату, с диапазоном и медианой только отобранных точек.

* {overlap('olci')}
* {overlap('glcd')}
* Aqua — только контекст по дате окончания композита, число строк {over['aqua']['context']['rows']}. TSM не используется как мутность.

**Подтверждённых пар для калибровки 0.** В AlgaDoc-pixel-audit.csv — результат отдельной проверки точек.

* GLCD — в 25 из 49 ячеек по координатам есть оценка модели, в 24 пропуск без подмены соседней ячейкой. Повторно прочитаны три суточных поля из локального NetCDF в синусоидальной проекции MODIS. Средние воспроизведены и сверены с обоими архивами AlgaDoc. Время пролёта в сетке не указано.
* Sentinel-3 OLCI — в Финляндии для 1133 доступна центральная ячейка в 56 м от станции, но только 3 из 9 проходят маску качества проекта. У 1146 центральная ячейка в 46 м отклонена, есть OCNN_FAIL. У обеих станций радиус 200 м. В Швейцарии обе пробы 13 июня 2024 выходят за пределы ±3 часов относительно всей сцены, поэтому отдельные пиксели не загружались. Порог 5 из 9 и окно ±3 ч служат локальным консервативным фильтром, не критерием валидации алгоритма.
* Для раннего импортёра без MIT остаются 49 GLCD и 2 OLCI. Учитывать малое число независимых дней и выбор швейцарских профилей по доступности спутника.

В CSV используется дата отбора по местному времени и дата спутникового продукта. Среднее валидных ячеек OLCI CHL_NN и оценка [GLCD250-MOD](https://doi.org/10.5281/zenodo.22912781) хранятся раздельно. Пробы внутри одного озера и дня зависимы. Не переносить значение станции на всё озеро и на таксоны. Улучшение прогноза не проверялось. Для модели использовать отдельные колонки FNU и NTU, раздельные флаги способа и глубины отбора. Датированное соответствие в пределах озера не подтверждает совпадения конкретных пикселей.

### Источники и ограничения

* [Syke ja ELY-keskukset, VESLA](https://luontotieto.syke.fi/aineisto/pintavesien-tilan-vedenlaatuaineisto-vesla/), CC BY 4.0. OData, тип Lake, 14 604 результата CP до фильтрации. Исключены 253 L ниже предела количественного определения, 60 W с сомнительным качеством и консервативно 31 C за пределами порога, хотя C означает подтверждение. Сохранены коды определения, границы интервала в метрах и радиус станции. Время передано с исходным смещением VESLA +02:00 без догадок о переходе на летнее время, полночь у VESLA оставлена пустой. Ряд 2026 неполный. Также выгружено 24 916 SDT, нулевые значения отсеяны. TURB и TEMP только на 107 станциях 10 озёр с OLCI, до 2 м. Отброшены 58 L, 8 W по мутности, 4 отрицательных температуры в пресной воде. Повторяющиеся ключи объединены только при равных значениях, две конфликтные группы исключены. FNU отдельно от NTU. Код в скобках соответствует Determination_Id VESLA.
* [ARPAV EQB](https://opendata.arpa.veneto.it/dataset/laghi-eqb-clorofilla) и [Base](https://opendata.arpa.veneto.it/dataset/laghi-concentrazione-dei-parametri-di-base), CC BY 4.0. Связь по коду станции и названию, координаты переведены из EPSG:3003. Удалены все 444 пересечения с GEMS по станции, дате и параметру, в том числе при разных глубинах и округлении. В EQB нет точной глубины или метода, не подставлялись из соседней таблицы.
* [Zhai et al., 2024](https://doi.org/10.5281/zenodo.12730086), CC BY 4.0. Сохранён только флаг 0. Из 104 расхождений с Meta.csv ещё 82 точки подтверждены по координатам, дате, времени и величинам в [более ранней публикации авторов](https://doi.org/10.5281/zenodo.10434391), помечены crosschecked_10434391. Оставшиеся 22 точки исключены. Глубина 0,1–0,3 м — диапазон погружения YSI по [протоколу](https://doi.org/10.1038/s41597-024-03704-3), точная глубина отдельной записи неизвестна. SDD переведена из см в м.
* [ACT Government, Office of Water](https://www.data.act.gov.au/Environment/ACT-Lakes-and-Rivers-Water-Quality/kcii-s5em), © Australian Capital Territory. В поле лицензии портала указана [CC BY 3.0 AU](https://creativecommons.org/licenses/by/3.0/au/), в текстовом описании CC BY 4.0. Обе пометки сохранены. S — поверхность, T — интегральная проба трубкой, B — дно, числовая глубина в метрах. Реки исключены.
* [EPFL, LéXPLORE Core Dataset](https://lexplore.info/available-dataset/), Datalakes [809](https://api.datalakes-eawag.ch/datasets/809) и [851](https://api.datalakes-eawag.ch/datasets/851). В [справочнике](https://api.datalakes-eawag.ch/selectiontables) licenses_id 6 означает MIT, текст в AlgaDoc-MIT.txt. Для включения в основной код сохранить лицензии и атрибуцию. Взяты [координаты платформы](https://lexplore.info/short-introduction/) и нулевые маски качества. Из 3 профилей TRIP2 за 13.06.2024 UTC сохранено по одной реальной пробе с наименьшей глубиной до 2 м. Последняя приходится на следующий день в Europe/Zurich. В ряду Secchi 106 проб. При использовании данных сохранить уведомление AlgaDoc-MIT.txt.
* [HydroLAKES](https://www.hydrosheds.org/products/hydrolakes), Messager et al. (2016), CC BY 4.0. [Условия CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Изменения — отбор, конвертация, привязка и дедупликация. Приводить авторство при распространении.

### Безопасное подключение

Импорт только для чтения из корня проекта

```python
import runpy
sample = runpy.run_path('tasks/AlgaDoc-field/AlgaDoc-import.py')['samples']
rows = list(sample(history=True, metric='chlorophyll', lake=1430))
```

В CSV UTF-8 все поля читаются как строки. Ключ id, исходная запись source_file и source_record, station и station_kind, country, site, lon, lat, radius_m, hylak_id, spatial_status, geometry_file, date, time_local, depth_top_m и depth_bottom_m, sampling, metric, value, unit, method, flag, uncertainty, source, source_url, license, available_utc и observed_by_utc. Пустое поле означает отсутствие данных. Хлорофилл в µg/L, прозрачность в м, мутность в FNU или NTU без пересчёта, температура в °C. Профили нельзя целиком относить к поверхности. У {sum(not x['depth_top_m'] and x['metric']=='chlorophyll' for x in rows)} проб хлорофилла нет численной глубины.

Для прогноза использовать только sample(at=aware_datetime). Отбор должен быть раньше UTC-дня расчёта, версия данных доступна к моменту расчёта. Для Китая взято время создания открытого релиза Zenodo, для остальных точное время публикации пробы неизвестно, действует консервативный предел по моменту получения файла. Режим history=True предназначен для ретроспективного анализа. Будущие результаты, информация об их наличии и спутниковые совпадения не являются признаками. При разбиении выборки отделять целиком дни и озёра. Сохранять только как внешний источник станций, не создавать прогноз для отсутствующего в каталоге ID.

### Воспроизведение и проверка

Из корня проекта на имеющемся кэше, без загрузки и записи в основные файлы. Проверено локально.

```bash
cd tasks/AlgaDoc-field
export PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$HOME/.cache/algadoc/research/deps" TMPDIR="$HOME/.cache/algadoc/parallel/AlgaDoc-field"
P="$HOME/.cache/algadoc/venv/bin/python3"
"$P" AlgaDoc-field.py {' '.join(a['regions'])}
"$P" AlgaDoc-check.py
"$P" AlgaDoc-compat.py
"$P" AlgaDoc-pixels.py
"$P" AlgaDoc-handoff.py
```

AlgaDoc-audit.json содержит источники, URL запросов, время, SHA-256, причины отбраковки, контрольные суммы общих входов и результаты. AlgaDoc-pixel-inputs.json содержит контрольные суммы и диапазоны чтения проверки пикселей. Для повторного чтения двух озёр из имеющегося сжатого архива запустить `"$P" AlgaDoc-glcd.py`, для OLCI `"$P" AlgaDoc-olci.py` перед AlgaDoc-pixels.py. При повторной сборке AlgaDoc-olci.py читает из локального кэша только сохранённые диапазоны HDF5. В проверке использованы изменённые данные Copernicus Sentinel-3 за 2024 год. Базовая выгрузка и проверка работают без сети. При обновлении спутникового архива повторить сборку и отдельно пересмотреть новые совпадения. Внешние исходники и геометрии только в ~/.cache/algadoc/parallel/AlgaDoc-field/. Если кэш утерян, API могут уже отдавать другую версию, в особенности при постраничном запросе VESLA. Для проверки необходим прежний кэш или побайтно идентичный снимок. Исключены данные Environment Canterbury с неясными для выгрузки правами на распространение.
"""
p=root/'AlgaDoc-handoff.md'
t=p.with_suffix('.md.tmp')
t.write_text(text)
t.replace(p)
