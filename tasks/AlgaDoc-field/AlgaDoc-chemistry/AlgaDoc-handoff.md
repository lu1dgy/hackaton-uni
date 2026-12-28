# AlgaDoc • гидрохимия

Первая проверенная часть в `AlgaDoc-preview/`, 3 696 строк Тайваня, из них 3 414 числовых, 282 порога, 18 водохранилищ. Строки уже читаются через `runpy.run_path("AlgaDoc-import.py")["samples"](history=True, root="AlgaDoc-preview")`. Пробная часть полностью войдёт в основной файл. Не складывать их вместе. Основной файл `AlgaDoc-chemistry.csv.gz` в UTF-8, разделитель запятая, пустое поле означает отсутствие данных. Одна строка на параметр одной пробы, не среднее по озеру. Схема и пример реальной строки из Тайваня, сокращённый до ключевых полей.

```csv
id,hylak_id,country,waterbody,waterbody_kind,station,site,lon,lat,coordinate_role,site_radius_m,geometry_file,date,sample_time,time_basis,sample_id,sample_kind,depth_top_m,depth_bottom_m,depth_raw,source_parameter,analyte,basis,filtration,pretreatment,method,ec_temperature_c,source_value,source_unit,qualifier,value,unit,reported_bound,lod,loq,flag,uncertainty_raw,available_utc,observed_by_utc,source,source_url,license,source_file,source_row
```

```csv
hylak_id,date,station,depth_top_m,analyte,basis,filtration,qualifier,value,unit,source,source_row
177138,2026-11-02,TW:MOENV:2090,0.5,total_phosphorus,P,unknown,eq,0.015,mg P/L,TW_MOENV,9
```

`hylak_id` строка десятичных цифр, `date` локальная YYYY-MM-DD. `analyte` + `basis` + `unit` + `filtration` + `pretreatment` + `ec_temperature_c` определяют совместимость. Число только для `qualifier=eq`. При `lt` заполнена `reported_bound`, `value` пусто. Основа N или P, кислород mg O2/L, насыщение %, pH, µS/cm. Центры станций не служат координатами пробы. Для исторических запросов по доступности использовать `observed_by_utc` и исключать сам день отбора. Публикация каждой пробы отдельно неизвестна.
