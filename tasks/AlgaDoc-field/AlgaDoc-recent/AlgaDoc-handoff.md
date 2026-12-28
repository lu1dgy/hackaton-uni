# AlgaDoc · полевые данные Тайваня за 2025–2026 годы

Отдельное дополнение от 28.12.2026. В изолированной копии текущей функции `modules/outlook/field_import.py:run` проверено сохранение всех 38 352 прежних строк и добавление 1 663 новых. Итог теста 40 015, пропущено 0. Общие файлы, v3 и CLMS не изменялись.

## Измерения

| Даты отбора | Хлорофилл-а, мкг/л | Из них с 0,5 м | Секки, м | Мутность, NTU | Всего |
|---|---:|---:|---:|---:|---:|
| 13.01–16.12.2025 | 337 | 278 | 278 | 287 | 902 |
| 08.01–02.11.2026 | 274 | 213 | 213 | 274 | 761 |
| Оба года | 611 | 491 | 491 | 561 | 1 663 |

18 водохранилищ HydroLAKES, 62 станции, 83 календарные даты, 491 сочетание станции и даты, 124 сочетания озера и даты. Каждый выезд с хлорофиллом-а на глубине 0,5 м сопровождается измерением Секки. Ещё 120 проб хлорофилла-а с других глубин выделяются по полям `depth_top_m` и `depth_bottom_m`. Средние значения по водоёмам не вычислялись.

**Все 18 ID новые для проверенного среза AlgaDoc.** Пересечений с исходными каталогами lakes, more-lakes, insitu, field-index, optical-sites, GEMS/Water, GLCD и measurements не было. На существующих озёрах каталога и для пиксельной калибровки прирост равен нулю. Источник добавляет географическое покрытие. Наибольшая серия — Feitsui (翡翠水庫, ID 177138), 138 проб хлорофилла-а на 23 даты. По каждому ID сводка в [AlgaDoc-audit.json](AlgaDoc-audit.json).

## Источники и качество

- [Ministry of Environment, Taiwan · Environmental Water Quality Information](https://wq.moenv.gov.tw/EWQP/zh/ConService/DownLoad/HistoryData.aspx), исторический отчёт ODS. В форме выбраны водохранилища 水庫, все территории и водоёмы, 2025–2026. Для Feitsui автором наблюдений указана Taipei Feitsui Reservoir Administration. Время из графы отбора приведено как местное, пояс Asia/Taipei принят по месту. Отчёт обозначен как справочный, при расхождениях ведомство рекомендует годовой отчёт. Аналитические методики для отдельных проб хлорофилла и мутности не указаны. Для прозрачности применено [определение Secchi в справочнике ведомства](https://wq.moenv.gov.tw/EWQP/en/Encyclopedia/NounDefinition/Pedia_43.aspx).
- Из 915 исходных строк 55 без отбора исключено, осталось 860 реальных строк с хлорофиллом-а. Пустые `--` не заменялись. В [AlgaDoc-unlinked.csv.gz](AlgaDoc-unlinked.csv.gz) отдельно сохранены 249 результатов хлорофилла-а, 204 Секки и 227 мутности на 49 станциях без доказанного попадания в полигон. В итоговые 1 663 они не включены.
- [Реестр станций WQX_P_08](https://data.gov.tw/dataset/6395) сопоставлен по ID с обязательным совпадением водоёма, территории и названия станции. Дополнительно [открытая выгрузка WQX_P_03](https://data.gov.tw/dataset/6345) подтвердила 103 из 103 сравнимых значений, включая 35 хлорофилла-а, 29 Секки и 39 мутности, по коду станции, дате, времени, глубине, единицам и координатам. Это повторная публикация тех же проб, её строки не добавлялись.
- Проверены 270 исходных полигонов [HydroLAKES](https://www.hydrosheds.org/products/hydrolakes) с внутренними кольцами. На всех 111 станциях совпали проверки Shapely и независимый подсчёт пересечений луча. Привязка допустима только при единственном строгом попадании. Для географических координат TWD97 применено приближение [EPSG:3830](https://epsg.io/3830) с нулевыми переносами, точность операции порядка 1 м. У всех принятых станций до ближайшей границы более 5 м. Консервативная проверка по 100 000 м на градус помечает 223 записи с 11 станций у берега полем `near_shore_50m=1`. Ближайший водоём не подставлялся.
- Реестр содержит координаты станций. Точные GPS-точки каждого отбора и радиусы неизвестны. Сохранены `station_kind=station_center_only`, `pixel_eligible=0`. Результаты не характеризуют всё озеро. `available_utc` пусто, `observed_by_utc` фиксирует загрузку ODS 28 декабря 2026 года. Временной фильтр до этой даты исключает все пробы из прогнозных признаков.
- Страница загрузок LAWA при проверке вернула HTTP 403. В новозеландском [национальном наборе](https://www.stats.govt.nz/indicators/lake-water-quality-data-to-2024/) и [портале ANA Бразилии](https://qualidadedaagua.ana.gov.br/) найдено покрытие только до 2024 года. Для японской Касумигауры [условия NIES](https://db.cger.nies.go.jp/gem/moni-e/inter/GEMS/database/kasumi/contents/terms.html) ограничивают использование водных данных. Ничего из этих источников не включено.

## Подключение без потери v3

[AlgaDoc-field.csv.gz](AlgaDoc-field.csv.gz) и [AlgaDoc-monitoring-delta.zip](AlgaDoc-monitoring-delta.zip) содержат одни и те же принятые записи. CSV в схеме v3 дополнен полями источника и качества. В ZIP для каждого ID один JSON с полями `name` и `records`. Входом `field_import.SOURCE` остаётся v3. Подменять его этим каталогом или целиком заменять основной мониторинговый ZIP нельзя.

[AlgaDoc-import.py](AlgaDoc-import.py) читает только локальную добавку. Для независимой проверки из корня проекта можно использовать

```python
import runpy
tw = runpy.run_path("tasks/AlgaDoc-field/AlgaDoc-recent/AlgaDoc-import.py")
rows = list(tw["samples"](history=True, metric="chlorophyll"))
assert len(rows) == 611
```

Для среза по времени вместо `history=True` указывается `at=aware_datetime`. Для объединения в основном чате используйте `bundles()` единожды при формировании нового мониторингового архива. Проверенный пример в `dryrun` файла [AlgaDoc-check.py](AlgaDoc-check.py) сначала переносит все прежние элементы, затем добавляет 18 уникальных ID с проверкой отсутствия пересечений и увеличивает `monitoring["field"]["rows"]` на число принятых строк. При постоянной интеграции нужно также учитывать источники и пересчитать сводки, не допуская повторного добавления. Итоги проверки и хеши в [AlgaDoc-validation.json](AlgaDoc-validation.json).

## Воспроизведение от корня проекта

```bash
export PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
export PYTHONPATH="$HOME/.cache/algadoc/research/deps"
export TMPDIR="$HOME/.cache/algadoc/parallel/AlgaDoc-recent"
mkdir -p "$TMPDIR"
P="$HOME/.cache/algadoc/venv/bin/python3"
cd tasks/AlgaDoc-field/AlgaDoc-recent
"$P" AlgaDoc-check.py
"$P" AlgaDoc-download.py
"$P" AlgaDoc-build.py
"$P" AlgaDoc-check.py --full
```

Первый тест автономный. Остальные используют приватный кэш, полный тест также читает рабочий каталог и исходный кэш v3. Файлы проверки основного импортёра записываются только во временную подпапку своего кэша. В текущем срезе проверены все четыре команды. Полный тест рассчитан на состояние до интеграции и при повторном обнаружении тех же ID останавливается. Размер кэша около 4,2 МБ. Повторное получение данных в другой день может вернуть обновлённый отчёт или другие строки короткой выборки. По умолчанию сборка сверяет срез побайтно. Команды `AlgaDoc-build.py --write` и `AlgaDoc-check.py --full --save` предназначены только для переиздания в своей папке.

## Лицензии

Taiwan Ministry of Environment, Environmental Water Quality Information, reservoir monitoring 2025–2026. Feitsui records supplied by Taipei Feitsui Reservoir Administration. [Условия MOENV](https://www.moenv.gov.tw/announcement/publicdeclare/913.html), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).

Taiwan Ministry of Environment 2026, Basic Information of Reservoir Water Quality Monitoring Points WQX_P_08 and Reservoir Water Quality Monitoring Data WQX_P_03. [Open Government Data License v1.0](https://data.gov.tw/en/license), п. 4.2 допускает соблюдение через CC BY 4.0.

[HydroLAKES, Messager et al. (2016)](https://doi.org/10.1038/ncomms13603), CC BY 4.0. AlgaDoc нормализовал единицы и структуру, связал станции с полигонами и отделил записи без пространственного подтверждения.
