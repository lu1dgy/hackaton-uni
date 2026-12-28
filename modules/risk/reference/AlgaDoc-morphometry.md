# AlgaDoc · Проверка справочных размеров

**27 декабря 2026 года** · 89 таксонов · 40 карточек с исходными пропусками

Проверены все 73 поля со статусом `no_data`. Для 38 нашлись числовые значения с указанием объекта и оси измерения. В 35 полях оставлены пропуски. Покрытие выросло с 180 до **218 из 253 применимых полей** (с 71,1 % до 86,2 %). У 67 таксонов заполнены все применимые поля. На 22 карточках остались пробелы.

[Исходная выгрузка](AlgaDoc-37b28f8.json) совпадает побайтно с [файлом Ильи в коммите 37b28f8](https://github.com/lu1dgy/hackaton-uni/blob/37b28f8b6573520632b0a142c8d9e5a705312052/modules/risk/species.json). SHA-256 исходника `17e5a1d97e6ecf7be2911cb2f3fca4ac89a456dab86a84e0a64ed2de4e67707c`. [Реестр проверки](AlgaDoc-morphometry.json) хранит решения и библиографию. [Рабочие карточки](../species.json) содержат все исходные и добавленные сведения. [Команды для повторного импорта](../README.md#справочник-и-панель-ильи) находятся в руководстве.

## Что изменилось

| Объект | Поле | Применимо | Было чисел | Добавлено | Стало чисел | Осталось пустых |
|---|---|---:|---:|---:|---:|---:|
| Диаметр клетки | `cell_diameter` | 28 | 27 | 1 | 28 | 0 |
| Длина клетки | `cell_length` | 78 | 71 | 7 | 78 | 0 |
| Поперечник клетки | `cell_width` | 64 | 55 | 7 | 62 | 2 |
| Диаметр колонии | `colony_diameter` | 14 | 11 | 3 | 14 | 0 |
| Ширина нити или цепочки | `filament_width` | 34 | 7 | 12 | 19 | 15 |
| Длина нити или цепочки | `filament_length` | 35 | 9 | 8 | 17 | 18 |
| **Всего** | | **253** | **180** | **38** | **218** | **35** |

Сохранены 180 прежних значений, включая семь односторонних границ. Поля `not_applicable` (281) исключены из знаменателя и не менялись. Старые описания, география, сезонность и все ссылки исходника сохранены. Сверка относится к 73 исходным пропускам. Полного повторного рецензирования прежних 180 значений не проводилось.

### Как читать размеры

- Все числовые значения выражены в мкм. При переводе из миллиметров 1 мм равен 1000 мкм. Для одноимённых размеров из разных регионов и стадий выбран один явно указанный источник. Дополнительные данные остаются в примечании.
- В новых полях 22 опубликованных интервала, два обычных и два приближённых интервала, шесть интервалов выборочных средних, два отдельных средних, одно точное и одно приблизительное точечное значение, две верхние границы.
- Для `reported_point`, `approx_reported_point` и `reported_mean` обе числовые границы совпадают по соглашению схемы. Значение характеризует один промер или среднее. Для `sample_means_range` границы относятся к средним. Разброс индивидуальных размеров из них вывести нельзя.
- `typical_range` отделяет обычные значения от крайних. Знак ≈ передаёт приближённость. Для `upper_bound`, `approx_upper_bound` и `lower_bound` противоположная граница остаётся `null`. Пропуск `no_data` отличается от неприменимости и от нуля.
- Для клеток, колоний, трихомов и цепочек проверялись объект и ось. Число клеток в цепочке, перекрытие, размах щетинок, виток спирали и масштаб фотографии не пересчитывались в размеры. В F07 автор прямо определяет ширину нити в методике. В M48 размеры относятся к разным стадиям.
- Проверены названия, включая исторические сочетания и орфографические варианты. В записях с иным написанием сохранено имя из публикации. Подтверждение на уровне рода или предварительное определение вида с пометкой cf. не использовалось для числового заполнения. Пропуск означает, что подходящий промер не подтверждён при этой проверке.

### Что готово для глобуса

1. Источник справочных данных — `modules.risk.operator_checks.load_catalog()`. Ключом служит `taxon_id`. Входные данные могут использовать `code` или `legacy_id`. В панели локальный запрос `GET /reference` возвращает справочник отдельно от сценариев. Количество карточек определяется данными.
2. Для каждой из шести основ в таблице доступны суффиксы `_status`, `_min_um`, `_max_um` и `_source_id`. Готовая подпись `_um` не включает единицу и отсутствует у пропусков. Для показа нужно добавить «мкм», сохранить статус, знак приближения и оговорки. Ссылка на основной источник доступна через `source_urls[идентификатор]`.
3. Для 73 проверенных полей в `morphometry_review[основа]` есть `reviewed_on`, `note_ru`, `sources[]` с полями `id`, `title`, `url`, `locator`. У новых чисел есть `source_name`. Первая ссылка относится к выбранной величине. У пропуска ссылки объясняют решение, а основной `_source_id` и обе границы остаются `null`. Прежние текстовые сводки `reported_cell_size_ru`, `aggregation_notes_ru` и `morphometry_context_ru` отражают исходное описание.
4. Блок `operator_checks.species.reference` связывает карточку со сведениями о таксоне. Измерения и дата конкретной пробы принадлежат `operator_checks.species.sample`. Просмотр каталога не доказывает присутствия вида. Для каждого водоёма отдельно нужны фактические место, время, источник, метод и покрытие наблюдений. При их отсутствии показывается пропуск. Обобщать региональные примеры на другие водоёмы нельзя.
5. Вызов `assessment()` сохраняет контракт `request`, `risk`, `data_quality`. Связь с глобусом в этом изменении не включалась. Справочные размеры не определяют статус участка. Сценарии `simulation` остались локальными и не передавались в Live.

### Проверка результата

- Из снимка справочник пересобран без сети. Повторное применение сверки не меняет результат. Исходная книга XLSX в коммите отсутствует. Тест воспроизводит нужные листы из всех 89 исходных карточек во временной книге и дважды прогоняет её через импортёр.
- Проверены 77 тестов Python и отдельный сценарий Chrome. Сверены все 253 применимых поля, 73 примечания со ссылками и 35 пропусков. Проверены прямой переход к карточке, выбор по прежнему идентификатору, возврат к исходной пробе и переход к архивной точке. [Пример карточки C19](AlgaDoc-C19.png) и [мобильный вид M48](AlgaDoc-M48.png).
- Проверять ссылку следует вместе с указанным разделом или таблицей. Часть издателей ограничивает доступ. При наличии второй ссылки на копию указано её назначение. У многостраничных источников печатная нумерация может отличаться от номера страницы PDF.

## Сверка 73 полей

У каждого поля приведены статус, границы или причина пропуска, затем ссылки на проверенные места. Величины под разными заголовками относятся к разным объектам.

### C05 · *Dolichospermum circinale*

**01. Длина нити или цепочки · среднее 15 мкм**  
`filament_length` · `reported_mean`  
Средняя длина прямых нитей без слизистого чехла в лабораторном материале из водохранилищ северо-востока Бразилии. Разброс не указан. Для спиральных трихомов из исходной карточки это значение не подтверждено.

- [MORPH-01 · Oliveira et al. (2021). Science of the Total Environment 773, 145110. DOI статьи](<https://doi.org/10.1016/j.scitotenv.2021.145110>) — С. 2, конец § 2.1, D. circinale.
- [MORPH-02 · Oliveira et al. (2021). Hazardous cyanobacteria integrity response to velocity gradient and powdered activated carbon in water treatment plants. Science of the Total Environment 773, 145110](<https://repositorio.ufc.br/bitstream/riufc/73409/1/2021_art_asoalmeida1.pdf#page=2>) — С. 2, § 2.1, конец абзаца с описанием D. circinale. DOI 10.1016/j.scitotenv.2021.145110.
- [MORPH-03 · Oliveira и др. (2021), доступная копия статьи](<https://www.academia.edu/96132983/Hazardous_cyanobacteria_integrity_response_to_velocity_gradient_and_powdered_activated_carbon_in_water_treatment_plants>) — § 2.1, последний абзац, описание D. circinale.


### C06 · *Dolichospermum flos-aquae*

**02. Ширина нити или цепочки · 2,5–8,3 мкм**  
`filament_width` · `reported_range`  
В источнике указано *Anabaena flos-aquae*.  
Для морфовида со спиральными трихомами обычная ширина 4–7 мкм. В определителе крайние значения 2,5 и 8,3 мкм даны в скобках.

- [MORPH-04 · Komárek & Zapomělová (2007). Planktic morphospecies of the cyanobacterial genus Anabaena = subg. Dolichospermum – 1. part, coiled types. Fottea 7(1)](<https://fottea.czechphycology.cz/pdfs/fot/2007/01/01.pdf#page=7>) — С. 7, № 5, Anabaena flos-aquae, строка Width of trichomes.
- [MORPH-05 · Wacklin, Hoffmann & Komárek (2009). Nomenclatural validation of the genetically revised cyanobacterial genus Dolichospermum. Fottea 9(1)](<https://fottea.czechphycology.cz/pdfs/fot/2009/01/05.pdf#page=2>) — С. 60, Dolichospermum flos-aquae, базионим Anabaena flos-aquae.

**03. Длина нити или цепочки · 500–700 мкм**  
`filament_length` · `reported_range`  
Спиральные трихомы в начале массового развития. Позднее преобладали короткие трихомы длиной 50–120 мкм. Авторы изучали Можайское водохранилище и Canyon Ferry Lake в 2010–2014 гг. В тексте единица обозначена «мк».

- [MORPH-06 · Капков, Васильева и Лобакова (2019). Развитие потенциально токсичной цианобактерии Dolichospermum flos-aquae (Anabaena flos-aquae) в водоемах бореальной зоны. Вестник Московского университета, серия 16, 74(1)](<https://cyberleninka.ru/article/n/razvitie-potentsialno-toksichnoy-tsianobakterii-dolichospermum-flos-aquae-anabaena-flos-aquae-v-vodemah-borealnoy-zony>) — С. 21, «Результаты и обсуждение», правая колонка, абзац «В начале массового развития». Места и даты в разделе «Объекты исследования».


### C07 · *Dolichospermum lemmermannii*

**04. Ширина нити или цепочки · 2,5–6,9 мкм**  
`filament_width` · `reported_range`  
В источнике указано *Anabaena lemmermannii*.  
Обычная ширина трихома 4–6,9 мкм. Нижнее крайнее значение 2,5 мкм отмечено скобками. Авторы указывают на неоднородность морфовида.

- [MORPH-07 · Komárek & Zapomělová (2007). Planktic morphospecies of the cyanobacterial genus Anabaena = subg. Dolichospermum – 1. part, coiled types. Fottea 7(1)](<https://fottea.czechphycology.cz/pdfs/fot/2007/01/01.pdf#page=26>) — С. 26, № 23, Anabaena lemmermannii, строка Width of trichomes.
- [MORPH-08 · Wacklin, Hoffmann & Komárek (2009). Nomenclatural validation of the genetically revised cyanobacterial genus Dolichospermum. Fottea 9(1)](<https://fottea.czechphycology.cz/pdfs/fot/2009/01/05.pdf#page=4>) — С. 62, Dolichospermum lemmermannii, базионим Anabaena lemmermannii.

**05. Длина нити или цепочки · средние 37–52 мкм**  
`filament_length` · `sample_means_range`  
В источнике указано *Dolichospermum lemmermanii*.  
Озеро Ringsjön, Швеция, исходные пробы 2012 г. Авторы указывают максимальный линейный размер спиральной нити. Длина вдоль изгибов не уточнена. Средние ± стандартное отклонение за июнь, июль и август соответственно 52 ± 21, 41 ± 13 и 37 ± 13 мкм (n = 30). Границы относятся к средним. В таблице эпитет напечатан с одним n.

- [MORPH-09 · Urrutia-Cordero, Ekvall & Hansson (2016). Controlling Harmful Cyanobacteria. PLOS ONE 11, e0153032](<https://journals.plos.org/plosone/article?id=10.1371/journal.pone.0153032#pone-0153032-t001>) — Табл. 1, с. 6 PDF, Dolichospermum lemmermanii, столбцы Mean size за июнь, июль и август. Определение длины в подписи таблицы.
- [MORPH-08 · Wacklin, Hoffmann & Komárek (2009). Nomenclatural validation of the genetically revised cyanobacterial genus Dolichospermum. Fottea 9(1)](<https://fottea.czechphycology.cz/pdfs/fot/2009/01/05.pdf#page=4>) — С. 62, номенклатурное написание Dolichospermum lemmermannii со ссылкой на базионим.


### C08 · *Aphanizomenon flos-aquae*

**06. Ширина нити или цепочки · 4,5–8 мкм**  
`filament_width` · `reported_range`  
Ширина отдельного трихома обычно 4,5–6,5 мкм. Крайнее значение 8 мкм дано в скобках. Размеры пучков в определителе указаны отдельно.

- [MORPH-10 · Komárek & Komárková (2006). Diversity of Aphanizomenon-like cyanobacteria. Czech Phycology 6](<https://fottea.czechphycology.cz/pdfs/fot/2006/01/01.pdf#page=9>) — С. 9, определительная таблица Key, строка Aphanizomenon flos-aquae, столбец w [µm] of trichomes.

**07. Длина нити или цепочки · средние 147–301 мкм**  
`filament_length` · `sample_means_range`  
В источнике указано *Aphanizomenon flos-aquae var. flos-aquae*.  
Озеро Його, Япония, исследование с февраля 2006 по январь 2007 г. Диапазон средних длин отдельных трихомов номинативной разновидности в разных пробах. Длина пучков и сведения о var. klebahnii исключены.

- [MORPH-11 · Yamamoto (2009). Environmental factors that determine the occurrence and seasonal dynamics of Aphanizomenon flos-aquae. Journal of Limnology 68(1)](<https://www.jlimnol.it/jlimnol/article/download/jlimnol.2009.122/163/325#page=4>) — С. 125, § 3.1, второй абзац, Lake Yogo, рис. 2B.


### C09 · *Aphanizomenon gracile*

**08. Ширина нити или цепочки · средние 2,12–2,24 мкм**  
`filament_width` · `sample_means_range`  
В лабораторном образце SAG 31.79 наблюдали две формы нитей. В двух группах средняя толщина нити составила 2,12 ± 0,44 и 2,24 ± 0,53 мкм (стандартное отклонение, по 210 измерений). Границы относятся к средним по группам.

- [MORPH-12 · Wejnerowski, Cerbin & Dziuba (2015). Thicker filaments of Aphanizomenon gracile are more harmful to Daphnia than thinner Cylindrospermopsis raciborskii. Zoological Studies 54, 2](<https://pmc.ncbi.nlm.nih.gov/articles/PMC6661295/>) — Табл. 1, строки Low-Aph и High-Aph, столбец Thickness of filaments. Образец указан в начале Methods.
- [MORPH-13 · Wejnerowski, Cerbin & Dziuba (2015). Zoological Studies 54, 2. Страница издателя](<https://link.springer.com/article/10.1186/s40555-014-0084-5>) — Табл. 1, строки Low-Aph и High-Aph.

**09. Длина нити или цепочки · средние 63–148 мкм**  
`filament_length` · `sample_means_range`  
Озеро Ringsjön, Швеция, исходные пробы 2012 г. Длина прямых нитей в июне, июле и августе в среднем составила 63 ± 40, 116 ± 72 и 148 ± 55 мкм соответственно (стандартное отклонение, n = 30). Границы относятся к средним.

- [MORPH-09 · Urrutia-Cordero, Ekvall & Hansson (2016). Controlling Harmful Cyanobacteria. PLOS ONE 11, e0153032](<https://journals.plos.org/plosone/article?id=10.1371/journal.pone.0153032#pone-0153032-t001>) — Табл. 1, с. 6 PDF, Aphanizomenon gracile, столбцы Mean size за июнь, июль и август. Определение длины в подписи таблицы.


### C11 · *Raphidiopsis raciborskii*

**10. Ширина нити или цепочки · 1,8–4 мкм**  
`filament_width` · `reported_range`  
В источнике указано *Cylindrospermopsis raciborskii*.  
В сводной таблице обычная ширина трихома 2–4 мкм, нижнее крайнее значение 1,8 мкм дано в скобках. Длина первичных нитей в исходной карточке относится к другой выборке.

- [MORPH-14 · Horecká & Komárek (1979). Taxonomic position of three planktonic blue-green algae from the genera Aphanizomenon and Cylindrospermopsis. Preslia 51](<https://www.preslia.cz/article/pdf?id=11098#page=18>) — Табл. 2, заголовок строки Width of trichomes на с. 304, продолжение на с. 306, столбец Resulting data, между признаками перегородок и длиной клеток.
- [MORPH-15 · LPSN, DSMZ. Cylindrospermopsis raciborskii](<https://lpsn.dsmz.de/species/cylindrospermopsis-raciborskii>) — Поля Correct name и Synonyms, Raphidiopsis raciborskii.


### C12 · *Sphaerospermopsis aphanizomenoides*

**11. Ширина нити или цепочки · 2–15 мкм**  
`filament_width` · `reported_range`  
В источнике указано *Aphanizomenon aphanizomenoides*.  
Ширина трихомов по сводке 2–8 мкм, крайнее значение 15 мкм авторы указывают в скобках. В таблице использовано прежнее имя Anabaena aphanizomenoides, в тексте — Aphanizomenon aphanizomenoides. Длина из исходной карточки относится к другой выборке.

- [MORPH-16 · Horecká & Komárek (1979). Taxonomic position of three planktonic blue-green algae from the genera Aphanizomenon and Cylindrospermopsis. Preslia 51](<https://www.preslia.cz/article/pdf?id=11098#page=5>) — Табл. 1, строка Width of trichomes на с. 292, столбец Resulting data на с. 293, между длиной клеток и размером верхушечных клеток. Название в тексте на с. 295.
- [MORPH-17 · LPSN, DSMZ. Sphaerospermopsis aphanizomenoides](<https://lpsn.dsmz.de/species/sphaerospermopsis-aphanizomenoides>) — Поля Basonym и Synonyms, Anabaena aphanizomenoides и Aphanizomenon aphanizomenoides.


### C13 · *Planktothrix agardhii*

**12. Длина нити или цепочки · средние 212–326 мкм**  
`filament_length` · `sample_means_range`  
Озеро Ringsjön, Швеция, 2012 г. Для прямых нитей средние ± стандартное отклонение за июнь, июль и август составили 212 ± 93, 326 ± 162 и 297 ± 145 мкм (n = 30). Границы охватывают средние. В корейской флоре указано до 300 мкм. Этот предел относится только к тому описанию.

- [MORPH-09 · Urrutia-Cordero, Ekvall & Hansson (2016). Controlling Harmful Cyanobacteria. PLOS ONE 11, e0153032](<https://journals.plos.org/plosone/article?id=10.1371/journal.pone.0153032#pone-0153032-t001>) — Табл. 1, с. 6 PDF, Planktothrix agardhii, строка Straight filaments, три столбца Mean size.
- [MORPH-18 · Park, Algal Flora of Korea 5(2), Freshwater Cyanoprokaryota II, 2012](<https://www.nibr.go.kr/aiibook/catImage/205/Algal%20flora%20of%20Korea%205_2E.pdf#page=58>) — № 22, P. agardhii, с. 49–50, описание трихомов к рис. 25A, перед № 23.


### C15 · *Nodularia spumigena*

**13. Ширина нити или цепочки · 6–15 мкм**  
`filament_width` · `reported_range`  
Польский атлас балтийского фитопланктона прямо указывает ширину трихома. В соседней записи о клетках приведена другая величина.

- [MORPH-19 · Morski Instytut Rybacki – PIB, Cyanobacteria](<https://mir.gdynia.pl/fitoplankton/cyanobacteria/#:~:text=filament%20(trichome)%206-15>) — Nodularia spumigena, Mertens ex Bornet & Flahault, 1888, строка SIZE (filament / trichome)


### C16 · *Gloeotrichia echinulata*

**14. Ширина нити или цепочки · 6,1 мкм**  
`filament_width` · `reported_point`  
Одно значение у основания сужающегося трихома. Бихар, Индия, образец Samastipur-6 от 22.10.2017. Ширина меняется вдоль нити.

- [MORPH-20 · Bharati и др., Blue-Green Algal Diversity from Central Bihar, India, 2020](<https://www.cbaj.in/index.php/journal/article/download/203/58/#page=5>) — № 19, Gloeotrichia echinulata, описание к рис. 3S, образец Samastipur-6

**15. Длина нити или цепочки · нет данных**  
`filament_length` · `no_data`  
В Бихаре авторы указали ширину основания и форму верхушки. В Непале длину измерили у var. berhampurense. Для видовой карточки эти данные не использованы. По радиусу колонии длину нити не определяли.

- [MORPH-20 · Bharati и др., Blue-Green Algal Diversity from Central Bihar, India, 2020](<https://www.cbaj.in/index.php/journal/article/download/203/58/#page=5>) — № 19, Gloeotrichia echinulata, описание к рис. 3S, образец Samastipur-6
- [MORPH-21 · Rai и Misra, Freshwater Cyanophyceae from East Nepal, 2010](<https://www.banglajol.info/index.php/BJPT/article/view/6694/5156#page=15>) — С. 135, № 44, G. echinulata var. berhampurense


### C17 · *Microcoleus autumnalis*

**16. Длина нити или цепочки · нет данных**  
`filament_length` · `no_data`  
В описании нити названы длинными. Числа относятся к ширине трихома и пропорциям клеток. Измерения целой нити в мкм подтвердить не удалось.

- [MORPH-22 · Teneva и др., Polyphasic characterisation of Microcoleus autumnalis, 2023](<https://doi.org/10.3897/BDJ.11.e100525>) — С. 9, описание нитей и трихомов к рис. 1A–D


### C18 · *Tychonema bourrellyi*

**17. Длина клетки · 3,2–8 мкм**  
`cell_length` · `reported_range`  
Длина клетки в уточнённом описании по образцу CCAP 1459/11B (группа V). Авторы приводят длину отдельно от ширины. Исходная ширина в карточке получена из другого источника.

- [MORPH-23 · Suda и др., Taxonomic revision of water-bloom-forming species of oscillatorioid cyanobacteria, 2002](<https://doi.org/10.1099/00207713-52-5-1577>) — С. 1594, Emended description of Tychonema bourrellyi, абзац к рис. 6g

**18. Ширина нити или цепочки · 4–6 мкм**  
`filament_width` · `reported_range`  
В диагностическом сравнении трёх видов авторы указывают ширину нити для планктонного T. bourrellyi. Диапазон частично перекрывается с T. tenue.

- [MORPH-24 · Salmaso и др., Planktic Tychonema (Cyanobacteria) in the large lakes south of the Alps, 2016](<https://academic.oup.com/femsec/article/92/10/fiw155/2197861>) — С. 7, Discussion, абзац о различиях T. bourrellyi, T. bornetii и T. tenue


### C19 · *Trichodesmium erythraeum*

**19. Поперечник клетки · обычно 7–11 мкм**  
`cell_width` · `typical_range`  
Редкое значение 21 мкм авторы приводят отдельно. Здесь указан обычный диапазон ширины клетки.

- [MORPH-25 · Cronberg, Carpenter и Carmichael, Manual on harmful marine microalgae, ЮНЕСКО, 2003](<https://www.intesal.cl/assets/uploads/2021/04/Manual-on-harmful-microalgae-2004.pdf#page=522>) — С. 538, гл. 19, Trichodesmium, абзац T. erythraeum с отсылкой к рис. 19.7A, B, перед § 19.4.1.3

**20. Диаметр колонии · 45–160 мкм**  
`colony_diameter` · `reported_range`  
Канкесантурай, Шри-Ланка, 28.03.2021, 30 повторов. Для плоских колоний авторы отдельно указали поперечный диаметр и продольную длину.

- [MORPH-26 · Kuganathan и др., First record of Trichodesmium Erythraeum … in the Coastal Waters of Kankesanthurai, 2023](<https://link.springer.com/article/10.1007/s41208-023-00548-3#Tab1>) — Табл. 1, строка T. erythraeum, столбец Colony diameter (µm). Полный текст у издателя по подписке
- [MORPH-27 · Kuganathan и др. (2023), копия таблицы в тексте статьи](<https://id.scribd.com/document/673803939/makalah-plankton>) — Табл. 1, Colony diameter, T. erythraeum (n = 30).


### C20 · *Trichodesmium thiebautii*

**21. Поперечник клетки · 11–14 мкм**  
`cell_width` · `reported_range`  
Полевой материал у побережья Гаваны, Куба. Ширина отдельных клеток из описания колоний с параллельными или скрученными трихомами. Размеры нитей в исходной карточке относятся к другой популяции.

- [MORPH-28 · Peraza-Escarrá и др., Diversity and distribution of phytoplankton in coastal and oceanic waters off Havana City, 2018](<https://biblat.unam.mx/hevila/Revistadeinvestigacionesmarinas/2018/vol38/no2/4.pdf#page=12>) — С. 62, абзац Trichodesmium thiebautii, фраза о ширине и длине изодиаметрических клеток

**22. Диаметр колонии · 90–360 мкм**  
`colony_diameter` · `reported_range`  
Канкесантурай, Шри-Ланка, 28.03.2021, 10 повторов. Поперечный диаметр колоний. В таблице опечатка «T. thiebautti», в аннотации, основном тексте и подписи к рис. 4 вид назван T. thiebautii.

- [MORPH-26 · Kuganathan и др., First record of Trichodesmium Erythraeum … in the Coastal Waters of Kankesanthurai, 2023](<https://link.springer.com/article/10.1007/s41208-023-00548-3#Tab1>) — Табл. 1, строка T. thiebautti, столбец Colony diameter (µm). Полный текст у издателя по подписке
- [MORPH-27 · Kuganathan и др. (2023), копия таблицы в тексте статьи](<https://id.scribd.com/document/673803939/makalah-plankton>) — Табл. 1, Colony diameter, T. thiebautti (n = 10).


### F07 · *Aulacoseira granulata*

**23. Ширина нити или цепочки · 2,5–10 мкм**  
`filament_width` · `reported_range`  
Пруд Opatovický, Чехия, сентябрь 1986–1988, всего 7500 клеток. Автор прямо определяет ширину нити как диаметр створки. Пределы трёх годовых выборок составляют 3,75–10, 2,5–7,5 и 2,5–7,5 мкм. Пропорции клеток близки к var. angustissima. С измерениями из Кинерета эти данные не объединяли.

- [MORPH-29 · Poulíčková, Morphological variability of natural populations of Aulacoseira granulata (2003)](<https://fottea.czechphycology.cz/pdfs/fot/2003/01/12.pdf#page=10>) — С. 134, табл. 1, Valve diameter, MIN и MAX за 1986–1988 гг. С. 128, обсуждение var. angustissima.
- [MORPH-30 · Poulíčková, Morphological variability of natural populations of Aulacoseira granulata (2003)](<https://fottea.czechphycology.cz/pdfs/fot/2003/01/12.pdf#page=2>) — С. 126, Materials and methods, последний абзац, определение filament width. См. также рис. 6 на с. 140, где указана ширина нити.


### F09 · *Asterionella formosa*

**24. Длина нити или цепочки · нет данных**  
`filament_length` · `no_data`  
В таблице приведён наибольший линейный размер всей звёздчатой колонии (среднее 140,0 мкм, стандартное отклонение 17,3 мкм). Авторы обозначили объект как колонию. Длина нити или цепочки отдельно не приведена.

- [MORPH-31 · Pearson & Duggan, Dividing the algal soup (2020)](<https://doi.org/10.1080/00288330.2019.1643382>) — С. 53, табл. 2, Asterionella formosa, столбцы Unit size и Structure (Colonial).
- [SIZE-31 · Spaulding, Asterionella formosa, Diatoms of North America (2012)](<https://diatoms.org/species/49167/asterionella_formosa>) — Identification, Description, абзац о соединении клеток у ножного полюса.


### F10 · *Stephanodiscus hantzschii*

**25. Длина клетки · средние 9,7–10,64 мкм**  
`cell_length` · `sample_means_range`  
В источнике указано *Stephanodiscus Hantzschii*.  
Высота клетки вдоль первальварной оси (между створками). В трёх лабораторных сериях для материала из озёр Плён средние составили 10,64 ± 1,5, 10,49 ± 1,48 и 9,7 ± 1,34 мкм. Границы охватывают только средние. Идентификация по работе 1961 года.

- [MORPH-33 · E.-M. Bursche, Changes in the chlorophyll content and in the cell volume in plankton algae (1961), перевод № 2718 (1973)](<https://waves-vagues.dfo-mpo.gc.ca/Library/123630.pdf#page=39>) — Раздел b) Stephanodiscus Hantzschii, с. 37 перевода (PDF 39), абзац об average height между отметками P. 626 и P. 627, серии II–IV.

**26. Ширина нити или цепочки · нет данных**  
`filament_width` · `no_data`  
У номинативной формы приведён диаметр створки. Авторы описывают цепочки из клеток, соединённых длинными шипами, без измерений поперечника цепочки.

- [SIZE-33 · Burge & Edlund, Stephanodiscus hantzschii, Diatoms of North America (2016)](<https://diatoms.org/species/51740/stephanodiscus_hantzschii>) — Разделы Diameter, Identification и Autecology, первое описание цепочек, соединённых шипами.

**27. Длина нити или цепочки · нет данных**  
`filament_length` · `no_data`  
Атлас отмечает, что клетки иногда образуют цепочки. Длина всей цепочки в мкм не приведена. По высоте одной клетки расстояния между клетками определить нельзя.

- [SIZE-33 · Burge & Edlund, Stephanodiscus hantzschii, Diatoms of North America (2016)](<https://diatoms.org/species/51740/stephanodiscus_hantzschii>) — Разделы Diameter, Identification и Autecology, первое описание цепочек, соединённых шипами.


### F11 · *Uroglena americana*

**28. Поперечник клетки · 5–7,5 мкм**  
`cell_width` · `reported_range`  
В источнике указано *Uroglenopsis americana*.  
Типовое местонахождение Buckmaster Pond, Норвуд, США. Ревизия связывает исходное название Uroglena americana с Uroglenopsis americana и сопоставляет новую выборку с описанием Calkins (5–7 мкм). Длина в исходной карточке относится к отдельному японскому материалу.

- [MORPH-35 · Pusztai & Škaloud, Elucidating the evolution and diversity of Uroglena-like colonial flagellates (2019)](<https://botany.natur.cuni.cz/skaloud/soubory/publikace/2019_Pusztai_Skaloud.pdf#page=9>) — С. 412, Uroglena and Uroglenopsis, сопоставление ширины клеток с Calkins (1892), предпоследний абзац. Место сбора в табл. 1.


### F12 · *Synura uvella*

**29. Длина клетки · 20–40 мкм**  
`cell_length` · `reported_range`  
В канадском атласе обе оси клетки измерены отдельно от колонии и цисты. В числе мест находок указаны озёра Виннипег и Саутерн-Индиан. Размер из карточки NIES без обозначения оси не использован.

- [MORPH-36 · Findlay & Kling, A Species List and Pictorial Reference to the Phytoplankton of Central and Northern Canada, Part II (1979)](<https://publications.gc.ca/collections/collection_2025/mpo-dfo/fs97-4/Fs97-4-1503-2-eng.pdf#page=95>) — С. 415, Synura uvella, Size, строка Cell – length.
- [MORPH-37 · Каталог правительства Канады, отчёт Fs97-4/1503E-PDF](<https://publications.gc.ca/site/eng/9.949392/publication.html>) — Часть II, с. 415, Synura uvella. При переходе через архив выберите Continue to publication.

**30. Поперечник клетки · 8–17 мкм**  
`cell_width` · `reported_range`  
В канадском атласе обе оси клетки измерены отдельно от колонии и цисты. В числе мест находок указаны озёра Виннипег и Саутерн-Индиан. Размер из карточки NIES без обозначения оси не использован.

- [MORPH-36 · Findlay & Kling, A Species List and Pictorial Reference to the Phytoplankton of Central and Northern Canada, Part II (1979)](<https://publications.gc.ca/collections/collection_2025/mpo-dfo/fs97-4/Fs97-4-1503-2-eng.pdf#page=95>) — С. 415, Synura uvella, Size, строка Cell – width.
- [MORPH-37 · Каталог правительства Канады, отчёт Fs97-4/1503E-PDF](<https://publications.gc.ca/site/eng/9.949392/publication.html>) — Часть II, с. 415, Synura uvella. При переходе через архив выберите Continue to publication.


### F14 · *Botryococcus braunii*

**31. Диаметр колонии · до 100 мкм**  
`colony_diameter` · `upper_bound`  
В описании материала озера Кайлана, Индия, дана только верхняя граница диаметра колонии неправильной формы. Морфологическая идентификация в пределах комплекса B. braunii. Размеры по двум осям из бразильского атласа сохранены отдельно.

- [MORPH-38 · Barupal & Narayan, Chlorophycean flora of Kaylana Lake, Jodhpur (Rajasthan), India (2016)](<https://storage.unitedwebnetwork.com/files/521/8beed642acb057257808af41d3a418a5.pdf#page=4>) — С. 4, Genus Botryococcus, пункт 1, B. braunii (рис. 1D), последнее предложение перед указанием местообитания.


### M04 · *Alexandrium catenella*

**32. Ширина нити или цепочки · нет данных**  
`filament_width` · `no_data`  
В аргентинских образцах измерили ширину отдельных клеток. Поперечник пары целиком не указан.

- [SIZE-46 · Tardivo Kubis et al. (2023). Phycology 3, 79–105. Морфология микроводорослей побережья Буэнос-Айреса](<https://www.mdpi.com/2673-9410/3/1/6>) — § 3.1.1, A. catenella, рис. 2A–C. В § 4 см. обсуждение одиночных клеток и пар.

**33. Длина нити или цепочки · нет данных**  
`filament_length` · `no_data`  
Встречались одиночные клетки и пары. Длина цепочки в мкм не приведена. Старые описания A. catenella без разграничения групп I и IV для этой записи ненадёжны.

- [SIZE-46 · Tardivo Kubis et al. (2023). Phycology 3, 79–105. Морфология микроводорослей побережья Буэнос-Айреса](<https://www.mdpi.com/2673-9410/3/1/6>) — § 3.1.1, A. catenella, рис. 2A–C. В § 4 см. обсуждение одиночных клеток и пар.


### M05 · *Alexandrium pacificum*

**34. Длина клетки · 27,7–36,6 мкм**  
`cell_length` · `reported_range`  
Длина отдельных клеток сицилийского изолята CNR–ACATSRA4. Диаметр в исходной карточке получен на другой выборке.

- [MORPH-40 · Lugliè et al. (2017). Microorganisms 5, 72. Морфология Alexandrium на Сардинии и Сицилии](<https://www.mdpi.com/2076-2607/5/4/72>) — § 3.1.1, Morphology of Alexandrium Strains, последний абзац об A. pacificum, CNR–ACATSRA4.

**35. Поперечник клетки · 28,5–37,4 мкм**  
`cell_width` · `reported_range`  
Ширина отдельных клеток сицилийского изолята CNR–ACATSRA4. Диаметр в исходной карточке получен на другой выборке.

- [MORPH-40 · Lugliè et al. (2017). Microorganisms 5, 72. Морфология Alexandrium на Сардинии и Сицилии](<https://www.mdpi.com/2076-2607/5/4/72>) — § 3.1.1, Morphology of Alexandrium Strains, последний абзац об A. pacificum, CNR–ACATSRA4.

**36. Ширина нити или цепочки · нет данных**  
`filament_width` · `no_data`  
В материале из Нового Южного Уэльса измерена ширина клеток (n = 15). Ширина всей цепочки не приведена.

- [MORPH-41 · Barua et al. (2020). Microorganisms 8, 905. Alexandrium pacificum в Новом Южном Уэльсе](<https://opus.lib.uts.edu.au/bitstream/10453/141755/2/Barua%20et%20al.%202020.pdf#page=10>) — С. 10, § 3.4, первый абзац, рис. 5–6.

**37. Длина нити или цепочки · нет данных**  
`filament_length` · `no_data`  
Авторы описали цепочки до 12 клеток у двух австралийских изолятов. Линейную длину цепочки не указали.

- [MORPH-41 · Barua et al. (2020). Microorganisms 8, 905. Alexandrium pacificum в Новом Южном Уэльсе](<https://opus.lib.uts.edu.au/bitstream/10453/141755/2/Barua%20et%20al.%202020.pdf#page=10>) — С. 10, § 3.4, первый абзац, рис. 5–6.


### M08 · *Alexandrium monilatum*

**38. Ширина нити или цепочки · нет данных**  
`filament_width` · `no_data`  
В определителе описана поперечная ось уплощённой клетки. Ширина цепочки отдельно не измерена.

- [SIZE-50 · Naturalis. Harmful Marine Dinoflagellates, Alexandrium monilatum](<https://dinoflagellates.linnaeus.naturalis.nl/linnaeus_ng/app/views/species/nsr_taxon.php?cat=TAB_DESCRIPTION&id=115834>) — Description, абзац о цепочках из 16 и более клеток, рис. 1–2.

**39. Длина нити или цепочки · нет данных**  
`filament_length` · `no_data`  
В обзоре Harris et al. величина 2 мм обсуждается исходя из числа клеток и среднего диаметра. Прямой промер целой цепочки не подтверждён.

- [MORPH-43 · Harris et al. (2020). Harmful Algae 92, 101707](<https://repository.library.noaa.gov/view/noaa/28825/noaa_28825_DS1.pdf#page=6>) — С. 6, § 2.9, Producing organism, абзац об Alexandrium monilatum.
- [SIZE-50 · Naturalis. Harmful Marine Dinoflagellates, Alexandrium monilatum](<https://dinoflagellates.linnaeus.naturalis.nl/linnaeus_ng/app/views/species/nsr_taxon.php?cat=TAB_DESCRIPTION&id=115834>) — Description, абзац о цепочках из 16 и более клеток, рис. 1–2.


### M10 · *Gymnodinium catenatum*

**40. Ширина нити или цепочки · нет данных**  
`filament_width` · `no_data`  
Определитель указывает ширину одиночной клетки и клетки в цепочке. Отдельного значения ширины всей цепочки нет.

- [SIZE-52 · Naturalis. Harmful Marine Dinoflagellates, Gymnodinium catenatum](<https://dinoflagellates.linnaeus.naturalis.nl/linnaeus_ng/app/views/species/nsr_taxon.php?id=115873>) — Description, размеры одиночных клеток и клеток в цепочках, рис. 4–8.

**41. Длина нити или цепочки · до 2000 мкм**  
`filament_length` · `upper_bound`  
В обзоре со ссылкой на Blackburn et al. (1989) прямо указано, что цепочка может достигать 2 мм (2000 мкм). Это верхняя граница из описания. Минимум не указан.

- [MORPH-45 · Smayda (1997). Harmful algal blooms and phytoplankton blooms in the sea. Limnology and Oceanography 42, 1137–1153](<https://www.vliz.be/imisdocs/publications/ocrd/222658.pdf#page=12>) — С. 1148, абзац о Gymnodinium catenatum с упоминанием 64 клеток и длины 2 мм.


### M11 · *Pyrodinium bahamense*

**42. Ширина нити или цепочки · нет данных**  
`filament_width` · `no_data`  
В таблице 9 приведён поперечник отдельных клеток P. bahamense var. compressum из Акапулько. Ширина цепочки не указана.

- [MORPH-46 · Meave del Castillo et al. (2020). Acta Botanica Mexicana 127, e1559. Динофлагелляты залива Акапулько](<https://www.scielo.org.mx/pdf/abm/n127/2448-7589-abm-127-e1559.pdf#page=17>) — С. 17, абзац о Pbc со ссылкой на рис. 11B–D. См. также табл. 9, размеры клеток.

**43. Длина нити или цепочки · нет данных**  
`filament_length` · `no_data`  
У P. bahamense var. compressum из Акапулько описано в среднем 8, максимум 16 клеток в цепочке. Длина в мкм не приведена.

- [MORPH-46 · Meave del Castillo et al. (2020). Acta Botanica Mexicana 127, e1559. Динофлагелляты залива Акапулько](<https://www.scielo.org.mx/pdf/abm/n127/2448-7589-abm-127-e1559.pdf#page=17>) — С. 17, абзац о Pbc со ссылкой на рис. 11B–D. См. также табл. 9, размеры клеток.


### M25 · *Margalefidinium polykrikoides*

**44. Ширина нити или цепочки · нет данных**  
`filament_width` · `no_data`  
В карточке под прежним именем Cochlodinium polykrikoides дана ширина отдельных клеток. Поперечник цепочки не приведён.

- [SIZE-65 · Naturalis. Harmful Marine Dinoflagellates, Cochlodinium polykrikoides](<https://dinoflagellates.linnaeus.naturalis.nl/linnaeus_ng/app/views/species/taxon.php?id=115848>) — Description, описание цепочек и размеров клеток, рис. 1–3.

**45. Длина нити или цепочки · нет данных**  
`filament_length` · `no_data`  
В результатах Jiang длина выражена числом клеток. Средние в мкм из обсуждения согласуются с пересчётом по длине одной клетки. Независимый промер цепочки не подтверждён.

- [MORPH-48 · Jiang (2010). Ecological and evolutionary interactions between the copepod Acartia tonsa and the dinoflagellate Cochlodinium polykrikoides. Stony Brook University](<https://dspace.sunyconnect.suny.edu/server/api/core/bitstreams/cfb0b78a-1ebc-442b-93c0-4792bbb3242a/content#page=62>) — Гл. 4, рис. 4.1 и 4.3, средние в клетках на цепочку на с. 46. Discussion, с. 50, абзац со средними в мкм.
- [SIZE-65 · Naturalis. Harmful Marine Dinoflagellates, Cochlodinium polykrikoides](<https://dinoflagellates.linnaeus.naturalis.nl/linnaeus_ng/app/views/species/taxon.php?id=115848>) — Description, описание цепочек и размеров клеток, рис. 1–3.


### M26 · *Margalefidinium fulvescens*

**46. Ширина нити или цепочки · нет данных**  
`filament_width` · `no_data`  
Авторы измерили 50 клеток. Отдельно приведены размеры окружающей оболочки. Ширина цепочки отсутствует.

- [SIZE-66 · Hu et al. (2018). Acta Oceanologica Sinica 37(10), 11–17. Margalefidinium fulvescens из залива Цзяочжоу](<https://castjournals.cast.org.cn/joweb/aos/EN/1250742456497680696>) — § 3, Results, абзацы о вегетативных клетках и оболочке, рис. 1–3.

**47. Длина нити или цепочки · нет данных**  
`filament_length` · `no_data`  
Для залива Цзяочжоу указаны преимущественно цепочки из 2 или 4 клеток. Длины целых цепочек в мкм нет.

- [SIZE-66 · Hu et al. (2018). Acta Oceanologica Sinica 37(10), 11–17. Margalefidinium fulvescens из залива Цзяочжоу](<https://castjournals.cast.org.cn/joweb/aos/EN/1250742456497680696>) — § 3, Results, абзацы о вегетативных клетках и оболочке, рис. 1–3.


### M29 · *Pseudo-nitzschia australis*

**48. Ширина нити или цепочки · нет данных**  
`filament_width` · `no_data`  
Видовой столбец даёт ширину панциря в проекции со стороны створки. Поперечник всей ступенчатой цепочки не указан.

- [MORPH-50 · Skov et al. (1999). The diatom genus Pseudo-nitzschia. ICES Identification Leaflets for Plankton 185](<https://www.vliz.be/imisdocs/publications/ocrd/213532.pdf#page=11>) — Табл. 1, с. 11, столбец P. australis, строки Length, Width и Chains (overlap of cell length).

**49. Длина нити или цепочки · нет данных**  
`filament_length` · `no_data`  
Величина около 800 мкм у Lunven и др. иллюстрирует большую ось проекции крупной цепочки. Оценка в 1 мм зависит от поправки на ориентацию. Обе величины в качестве длины целой цепочки не использованы.

- [MORPH-52 · Lunven и др., In situ video and fluorescence analysis (VFA) of marine particles, 2012](<https://doi.org/10.4319/lom.2012.10.807>) — С. 813–814, VFA versus microscope, абзацы о P. australis и поправке на проекцию, рис. 5 и 7.
- [MORPH-50 · Skov et al. (1999). The diatom genus Pseudo-nitzschia. ICES Identification Leaflets for Plankton 185](<https://www.vliz.be/imisdocs/publications/ocrd/213532.pdf#page=11>) — Табл. 1, с. 11, столбец P. australis, строки Length, Width и Chains (overlap of cell length).


### M30 · *Pseudo-nitzschia multiseries*

**50. Ширина нити или цепочки · нет данных**  
`filament_width` · `no_data`  
В материалах из Аргентины независимо указана ширина панцирей из разных выборок. Ширину всей цепочки не приводят.

- [SIZE-46 · Tardivo Kubis et al. (2023). Phycology 3, 79–105. Морфология микроводорослей побережья Буэнос-Айреса](<https://www.mdpi.com/2673-9410/3/1/6>) — § 3.1.3, Pseudo-nitzschia multiseries, первый абзац описания, рис. 4A–B.

**51. Длина нити или цепочки · нет данных**  
`filament_length` · `no_data`  
Приведено перекрытие концов соседних клеток на ¼–⅓ длины. Цепочка из трёх клеток показана на микрофотографии без числового промера её длины.

- [SIZE-46 · Tardivo Kubis et al. (2023). Phycology 3, 79–105. Морфология микроводорослей побережья Буэнос-Айреса](<https://www.mdpi.com/2673-9410/3/1/6>) — § 3.1.3, Pseudo-nitzschia multiseries, первый абзац описания, рис. 4A–B.


### M31 · *Pseudo-nitzschia seriata*

**52. Ширина нити или цепочки · нет данных**  
`filament_width` · `no_data`  
Определитель разделяет формы P. seriata и даёт ширину створок каждой из них. Ширина целых цепочек не указана.

- [MORPH-50 · Skov et al. (1999). The diatom genus Pseudo-nitzschia. ICES Identification Leaflets for Plankton 185](<https://www.vliz.be/imisdocs/publications/ocrd/213532.pdf#page=11>) — Табл. 1, с. 11, столбец P. seriata f. seriata, строки Length, Width и Chains (overlap of cell length).

**53. Длина нити или цепочки · нет данных**  
`filament_length` · `no_data`  
Для типовой формы в определителе указана доля перекрытия соседних клеток. Надёжного видового промера цепочки в мкм не подтверждено.

- [MORPH-50 · Skov et al. (1999). The diatom genus Pseudo-nitzschia. ICES Identification Leaflets for Plankton 185](<https://www.vliz.be/imisdocs/publications/ocrd/213532.pdf#page=11>) — Табл. 1, с. 11, столбец P. seriata f. seriata, строки Length, Width и Chains (overlap of cell length).


### M32 · *Pseudo-nitzschia pungens*

**54. Ширина нити или цепочки · нет данных**  
`filament_width` · `no_data`  
Авторы отмечают совпадение ширины цепочки и одиночной клетки в этой выборке, но числового значения для P. pungens не дают. Соседний промер относится к P. fraudulenta.

- [MORPH-53 · Sourisseau et al. (2024). Sinking rates, orientation, and behavior of pennate diatoms. Journal of Phycology](<https://onlinelibrary.wiley.com/doi/full/10.1111/jpy.13463>) — Results, Culture and the chain length, первые два абзаца, рис. 2–3.

**55. Длина нити или цепочки · среднее 150 мкм**  
`filament_length` · `reported_mean`  
Средняя длина по всем частицам P. pungens, включая одиночные клетки как цепочки из одной клетки. Максимум превышал 0,5 мм (500 мкм). Точные границы не указаны.

- [MORPH-53 · Sourisseau et al. (2024). Sinking rates, orientation, and behavior of pennate diatoms. Journal of Phycology](<https://onlinelibrary.wiley.com/doi/full/10.1111/jpy.13463>) — Results, Culture and the chain length, первые два абзаца, рис. 2–3.


### M33 · *Pseudo-nitzschia fraudulenta*

**56. Ширина нити или цепочки · нет данных**  
`filament_width` · `no_data`  
В выборке из Каталонии приведена ширина створок. В работе Sourisseau et al. значение 8 мкм характеризует одиночные клетки P. fraudulenta. Ширина цепочки не указана.

- [MORPH-54 · Quijano-Scheggia et al. (2008). Identification and characterisation of the dominant Pseudo-nitzschia species along the NE Spanish coast. Scientia Marina 72, 343–359](<https://www.vliz.be/imisdocs/publications/136065.pdf#page=4>) — С. 346, табл. 1, строка P. fraudulenta, столбцы Length и Width.
- [MORPH-53 · Sourisseau et al. (2024). Sinking rates, orientation, and behavior of pennate diatoms. Journal of Phycology](<https://onlinelibrary.wiley.com/doi/full/10.1111/jpy.13463>) — Results, Culture and the chain length, первые два абзаца, рис. 2–3.

**57. Длина нити или цепочки · нет данных**  
`filament_length` · `no_data`  
В исследовании преобладали одиночные клетки P. fraudulenta. Размеры 39 × 8 мкм относятся к ним. Средняя длина цепочек 150 мкм в том же абзаце относится к P. pungens.

- [MORPH-53 · Sourisseau et al. (2024). Sinking rates, orientation, and behavior of pennate diatoms. Journal of Phycology](<https://onlinelibrary.wiley.com/doi/full/10.1111/jpy.13463>) — Results, Culture and the chain length, первые два абзаца, рис. 2–3.


### M34 · *Pseudo-nitzschia cuspidata*

**58. Ширина нити или цепочки · нет данных**  
`filament_width` · `no_data`  
Обе строки для P. cuspidata в сравнительной таблице описывают ширину створок. Промера цепочек по ширине нет.

- [SIZE-74 · Wang et al. (2026). Ocean and Polar Research, 10.4217/OPR.2026007. Сравнение видов Pseudo-nitzschia](<https://e-opr.org/articles/xml/m8MD/>) — Табл. 1, две строки P. cuspidata, столбцы Overlap, Length и Width.

**59. Длина нити или цепочки · нет данных**  
`filament_length` · `no_data`  
Для одной из выборок указано перекрытие соседних клеток на ⅙–⅐ длины. Числовая длина всей цепочки отсутствует.

- [SIZE-74 · Wang et al. (2026). Ocean and Polar Research, 10.4217/OPR.2026007. Сравнение видов Pseudo-nitzschia](<https://e-opr.org/articles/xml/m8MD/>) — Табл. 1, две строки P. cuspidata, столбцы Overlap, Length и Width.


### M35 · *Pseudo-nitzschia calliantha*

**60. Ширина нити или цепочки · нет данных**  
`filament_width` · `no_data`  
Для материала с побережья Каталонии в таблице измерений приведена ширина створок. Поперечник цепочки не приведён.

- [MORPH-54 · Quijano-Scheggia et al. (2008). Identification and characterisation of the dominant Pseudo-nitzschia species along the NE Spanish coast. Scientia Marina 72, 343–359](<https://www.vliz.be/imisdocs/publications/136065.pdf#page=4>) — С. 346, табл. 1, строка P. calliantha, столбцы Length и Width.

**61. Длина нити или цепочки · нет данных**  
`filament_length` · `no_data`  
В таблице указан размер отдельных створок под электронным микроскопом. Длина целых цепочек P. calliantha в мкм не указана.

- [MORPH-54 · Quijano-Scheggia et al. (2008). Identification and characterisation of the dominant Pseudo-nitzschia species along the NE Spanish coast. Scientia Marina 72, 343–359](<https://www.vliz.be/imisdocs/publications/136065.pdf#page=4>) — С. 346, табл. 1, строка P. calliantha, столбцы Length и Width.


### M36 · *Chaetoceros convolutus*

**62. Ширина нити или цепочки · 15–23 мкм**  
`filament_width` · `reported_range`  
Ширина прямых или слегка изогнутых цепочек по Cupp. В подписи к рисунку промеры даны в широком поясковом виде. Размах щетинок отдельно не учитывается.

- [MORPH-56 · Cupp (1943). Marine Plankton Diatoms of the West Coast of North America. University of California Press](<https://escholarship.org/content/qt922945w8/qt922945w8.pdf#page=115>) — С. 110, № 67, Chaetoceros convolutus, первое предложение. Ширины отдельных цепочек см. в подписи к рис. 67a, c, d на с. 112.
- [MORPH-57 · Cupp (1943), копия определителя](<https://www.scribd.com/document/25783550/Marine-Plankton-Diatoms-of-the-Coast-of-North-America>) — С. 110, № 67, Chaetoceros convolutus.

**63. Длина нити или цепочки · нет данных**  
`filament_length` · `no_data`  
Определитель описывает форму и ширину цепочки. В атласе UBC 25–60 мкм относится к перевальварной оси клетки. Длина щетинок приведена отдельно.

- [MORPH-56 · Cupp (1943). Marine Plankton Diatoms of the West Coast of North America. University of California Press](<https://escholarship.org/content/qt922945w8/qt922945w8.pdf#page=115>) — С. 110, № 67, Chaetoceros convolutus, первое предложение. Ширины отдельных цепочек см. в подписи к рис. 67a, c, d на с. 112.
- [SIZE-76 · University of British Columbia. Phytoplankton Encyclopedia Project, Chaetoceros convolutus](<https://phytoplankton.eoas.ubc.ca/research/phytoplankton/diatoms/centric/chaetoceros/c_convolutus.html>) — Строки Length (pervalvar axis) и Spine length, описание соединения клеток в цепочки.
- [MORPH-57 · Cupp (1943), копия определителя](<https://www.scribd.com/document/25783550/Marine-Plankton-Diatoms-of-the-Coast-of-North-America>) — С. 110, № 67, Chaetoceros convolutus.


### M37 · *Chaetoceros concavicornis*

**64. Длина клетки · обычно 25–28 мкм**  
`cell_length` · `typical_range`  
В эстуарии Хугли–Матла (Индия) длина клеток почти всегда составляла 25–28 мкм. Это обычные значения в выборке. Авторы также приводят общий интервал 20–30 мкм. В отдельном описании Gopinathan указано 30 мкм.

- [MORPH-59 · Mukherjee & De (2025). Light Microscopic Morphometry of Species under two Cosmopolitan Centric Diatom Coscinodiscus and Chaetoceros. DOI 10.54026/CIJOAR/1004](<https://www.corpuspublishers.com/assets/articles/cijoar-ra-25-1004.pdf#page=6>) — С. 6, Chaetoceros concavicornis [59], последнее предложение о длине клеток в исследованных образцах.
- [MORPH-60 · Gopinathan (1975). On new distributional records of plankton diatoms from the Indian Seas. Journal of the Marine Biological Association of India 17, 223–240](<https://eprints.cmfri.org.in/1448/1/Gopinathan_223-240.pdf#page=9>) — С. 231, Chaetoceros concavicornis, Fig. 1f, станция Varuna 2008, ноябрь 1963.

**65. Ширина нити или цепочки · 12–30 мкм**  
`filament_width` · `reported_range`  
Cupp прямо указывает ширину прямых цепочек. В подписи к рисунку даны промеры двух цепочек в широком поясковом виде (18 и 28 мкм). Размах щетинок отдельно не учитывается.

- [MORPH-61 · Cupp (1943). Marine Plankton Diatoms of the West Coast of North America. University of California Press](<https://escholarship.org/content/qt922945w8/qt922945w8.pdf#page=114>) — С. 109, № 66, Chaetoceros concavicornis, первое предложение. См. также подпись к рис. 66a–c на с. 111.
- [MORPH-57 · Cupp (1943), копия определителя](<https://www.scribd.com/document/25783550/Marine-Plankton-Diatoms-of-the-Coast-of-North-America>) — С. 109, № 66, Chaetoceros concavicornis.

**66. Длина нити или цепочки · нет данных**  
`filament_length` · `no_data`  
Описаны прямые цепочки с изогнутыми щетинками. Указанные Gopinathan 30 мкм относятся к длине отдельной клетки. Подтверждённой линейной длины цепочки нет.

- [MORPH-61 · Cupp (1943). Marine Plankton Diatoms of the West Coast of North America. University of California Press](<https://escholarship.org/content/qt922945w8/qt922945w8.pdf#page=114>) — С. 109, № 66, Chaetoceros concavicornis, первое предложение. См. также подпись к рис. 66a–c на с. 111.
- [MORPH-60 · Gopinathan (1975). On new distributional records of plankton diatoms from the Indian Seas. Journal of the Marine Biological Association of India 17, 223–240](<https://eprints.cmfri.org.in/1448/1/Gopinathan_223-240.pdf#page=9>) — С. 231, Chaetoceros concavicornis, Fig. 1f, станция Varuna 2008, ноябрь 1963.
- [MORPH-57 · Cupp (1943), копия определителя](<https://www.scribd.com/document/25783550/Marine-Plankton-Diatoms-of-the-Coast-of-North-America>) — С. 109, № 66, Chaetoceros concavicornis.


### M42 · *Pseudochattonella verruculosa*

**67. Длина клетки · ≈10–25 мкм**  
`cell_length` · `approx_reported_range`  
Приблизительные размеры клеток в полевых пробах из залива Руакака, пролив Куин-Шарлотт, Новая Зеландия, июнь 2010 года. Форма менялась от овальной до каплевидной. Авторы подтвердили вид по LSU рРНК.

- [MORPH-62 · MacKenzie et al., Mortalities of sea-cage salmon (Oncorhynchus tshawytscha) due to a bloom of Pseudochattonella verruculosa (Dictyochophyceae) in Queen Charlotte Sound, New Zealand (2011), DOI 10.1016/j.hal.2011.07.003](<https://www.sciencedirect.com/science/article/abs/pii/S1568988311000837>) — Phytoplankton, первый абзац, размеры клеток в пробах воды, ось long (рис. 2–3).

**68. Поперечник клетки · ≈7–10 мкм**  
`cell_width` · `approx_reported_range`  
Приблизительные размеры клеток в полевых пробах из залива Руакака, пролив Куин-Шарлотт, Новая Зеландия, июнь 2010 года. Форма менялась от овальной до каплевидной. Авторы подтвердили вид по LSU рРНК.

- [MORPH-62 · MacKenzie et al., Mortalities of sea-cage salmon (Oncorhynchus tshawytscha) due to a bloom of Pseudochattonella verruculosa (Dictyochophyceae) in Queen Charlotte Sound, New Zealand (2011), DOI 10.1016/j.hal.2011.07.003](<https://www.sciencedirect.com/science/article/abs/pii/S1568988311000837>) — Phytoplankton, первый абзац, размеры клеток в пробах воды, ось wide (рис. 2–3).


### M44 · *Prymnesium polylepis*

**69. Поперечник клетки · 5–9 мкм**  
`cell_width` · `reported_range`  
В источнике указано *Chrysochromulina polylepis*.  
Ширина подвижной клетки по первоописанию под базионимом Chrysochromulina polylepis. В том же описании длина составляет 6–12 мкм. Исходные классы длины HELCOM и расчётные ширины относятся к другой сводке.

- [MORPH-63 · Manton & Parke, Chrysochromulina polylepis (1962), первоописание в Nannotax3](<https://www.mikrotax.org/Nannotax3/index.php?module=ntax_Farinacci&taxon=Chrysochromulina+polylepis>) — Original Description, первое предложение, breadth. См. также Size и Current identification для переноса в Prymnesium.


### M47 · *Phaeocystis pouchetii*

**70. Поперечник клетки · нет данных**  
`cell_width` · `no_data`  
В обзоре для округлой жгутиковой стадии указан средний диаметр 5 мкм. Отдельной ширины клетки нет. Парные размеры в этом абзаце относятся к чешуйкам.

- [MORPH-64 · Medlin & Zingone, A taxonomic review of the genus Phaeocystis (2007), DOI 10.1007/s10533-007-9087-1](<https://repository.geologyscience.ru/server/api/core/bitstreams/5e4e8153-9d03-40a6-a3cf-101e777675d1/content#page=8>) — С. 10, Formally described species, абзац Flagellated stages of P. pouchetii (рис. 6a).


### M48 · *Phaeocystis antarctica*

**71. Диаметр клетки · 4–6 мкм**  
`cell_diameter` · `reported_range`  
Диаметр округлых или слегка четырёхугольных клеток внутри колонии. Материал из атлантического сектора Антарктики. Для неподвижных клеток вне колонии авторы отдельно указали около 6–7 мкм.

- [MORPH-65 · Zingone et al., Morphological characterization of Phaeocystis antarctica (2011), DOI 10.2216/11-36.1](<https://www.researchgate.net/publication/257609034_Morphological_characterization_ofPhaeocystis_antarcticaPrymnesiophyceae>) — Results, Morphology, с. 653, абзац о колониях (рис. 1–10), предложение о диаметре colonial cells.
- [SIZE-89 · Zingone et al., Morphological characterization of Phaeocystis antarctica (2011)](<https://www.tandfonline.com/doi/abs/10.2216/11-36.1>) — Аннотация и DOI. Обозначения осей приведены в полном тексте статьи.

**72. Длина клетки · ≈6 мкм**  
`cell_length` · `approx_reported_point`  
Длина овальных или грушевидных жгутиковых клеток из атлантического сектора Антарктики. Размер около 4 мкм у округлых форм и общий интервал 3,5–6,5 мкм из аннотации даны без выделения продольной оси.

- [MORPH-65 · Zingone et al., Morphological characterization of Phaeocystis antarctica (2011), DOI 10.2216/11-36.1](<https://www.researchgate.net/publication/257609034_Morphological_characterization_ofPhaeocystis_antarcticaPrymnesiophyceae>) — Results, Morphology, с. 654, абзац о жгутиковых стадиях (рис. 5, 18–25), фраза об oval or pear-shaped cells.
- [SIZE-89 · Zingone et al., Morphological characterization of Phaeocystis antarctica (2011)](<https://www.tandfonline.com/doi/abs/10.2216/11-36.1>) — Аннотация и DOI. Обозначения осей приведены в полном тексте статьи.

**73. Поперечник клетки · нет данных**  
`cell_width` · `no_data`  
Для вытянутой жгутиковой клетки приведена длина. У колониальных клеток измерен диаметр. Отдельное измерение ширины тела не приведено, а поперечники чешуек и других структур для этого поля непригодны. В NCMA у CCMP1871 определение вида предварительное (cf.).

- [MORPH-65 · Zingone et al., Morphological characterization of Phaeocystis antarctica (2011), DOI 10.2216/11-36.1](<https://www.researchgate.net/publication/257609034_Morphological_characterization_ofPhaeocystis_antarcticaPrymnesiophyceae>) — Results, Morphology, с. 653–656, описание клеток в колониях и жгутиковых стадий, рис. 1, 18–27.
- [SIZE-89 · Zingone et al., Morphological characterization of Phaeocystis antarctica (2011)](<https://www.tandfonline.com/doi/abs/10.2216/11-36.1>) — Аннотация и DOI. Обозначения осей приведены в полном тексте статьи.
- [MORPH-67 · Bigelow Laboratory, NCMA, карточка CCMP1871](<https://ncma.bigelow.org/CCMP1871>) — Название в каталоге Phaeocystis antarctica_cf. Поля Cell Width (Min/Max) относятся к материалу с неопределённой видовой принадлежностью.
