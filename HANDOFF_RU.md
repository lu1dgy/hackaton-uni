# AlgaDoc · Передача Саше · Weather 2.0.0

**Статус: погодный модуль реализован по актуальному заданию, проверен офлайн и на реальном Open-Meteo.**
Контракт сверялся с main на коммите 7d887af56c857f69d6ce710480d251db924f3586:
[tasks/yasha.md](https://github.com/lu1dgy/hackaton-uni/blob/main/tasks/yasha.md),
[tasks/contract.md](https://github.com/lu1dgy/hackaton-uni/blob/main/tasks/contract.md).
Изменена только наша ветка yasha; water/risk/интеграционное приложение не менялись.

## Подключение

Python 3.11+, внешних зависимостей нет. Запуск из корня checkout.

```python
from modules.weather import WeatherService
from modules.weather.models import isoformat_z, utc_now

weather_service = WeatherService()
request = {
    "reservoir_id": "kinneret", "lat": 32.82, "lon": 35.59,
    "as_of": isoformat_z(utc_now()), "horizon_hours": 24,
}
weather = weather_service.fetch(request, mode="live")
```

**Время совместного расчёта.** Передай один request погодному и водному сервисам.
Live request.as_of — время начала получения; как в командном fetch_inputs.py,
после получения обоих блоков зафиксируй итоговый общий as_of текущим UTC.
Не меняй available_at в ответах: это время первого получения. Перед расчётом risk
проверь available_at <= итоговый as_of для каждого блока и observed_at <= as_of.
В отдельном погодном запуске это уже делает fetch_result(request).
В историческом режиме as_of намеренно НЕ обновляется; неподходящие снимки не подменяются свежим прогнозом.
Если граница часа прошла во время сбора, сверяй for_time с итоговым as_of
(на стороне общей интеграции) и при необходимости обнови прогноз.

## Формат и ограничения

Вход: reservoir_id, lat, lon (WGS84), as_of (ISO 8601 с timezone), horizon_hours
(целое 1–384). Нормализуем UTC с Z. Координаты выбираются произвольно,
cell_selection=nearest, GMT, м/с и °C; 4 поля:

| Поле | Единица |
|---|---|
| air_temp_c | °C |
| wind_m_s | м/с |
| precip_mm | мм за предыдущий час |
| shortwave_w_m2 | Вт/м², среднее за час |

Выход: mode, source, available_at, issued_at, forecast, observations, limitation.
issued_at=null (Open-Meteo не даёт точное время выпуска в стандартном ответе).
for_time — следующий целый час UTC и далее, не включаем текущую границу.
При полном ответе ровно N часов; неполный ответ не дорисовывается, отсутствующие
значения null. Прогноз температуры воздуха не является температурой воды.
Наблюдения метеостанций не добавлялись (не обязательная часть задания), observations=[].
Модуль не делает выводов о цветении или токсинах.

## Режимы и изоляция

- live: актуальный прогноз или свежий кэш до 15 мин при полном покрытии текущего горизонта.
- archive: снимок с исходным available_at <= as_of. История сохраняется;
  при отказе API можно получить явно помеченный архивный fallback возрастом до 6 ч
  с оставшимися будущими слотами, либо пустой forecast с причиной. При истёкших слотах
  данные не подставляются. Неудача API не перезаписывает прежний снимок.
- simulation: только явно переданный fixture с mode=simulation, изолирован от реальных данных.
- auto (по умолчанию): запрос старше 15 минут обрабатывается как archive.
  Для принудительно live старый as_of отвергается, передай актуальный UTC.
- Хранилище: идентичность = ID + координаты + горизонт; отдельно сохраняются версии по
  времени получения. Изменение координат под прежним ID и смена горизонта не смешивают кэш.
  Ключи хэшируются, файлы записываются атомарно. TTL 900 с, fallback 21600 с —
  выбранные на этапе MVP конфигурируемые значения, не научные пороги.
  Автоматическое удаление истории не реализовано (политика хранения приложения).

## Команды

```sh
python -m unittest discover -s tests -v
python -m modules.weather.cli --request examples/request.json --now
python -m modules.weather.cli --request examples/weather_archive_response.json --mode archive --snapshot examples/weather_archive_response.json
python -m modules.weather.smoke --timeout 15 --output weather_live_results.json
```

Если запрос невалиден, CLI возвращает error в stderr и код 1.
Отказ внешнего API для валидного запроса — штатный JSON с пустым forecast или fallback,
проверяй limitation и покрытие, не только exit code. Скрипт smoke для приёмки
возвращает 1 при неполном live-прогнозе. При историческом воспроизведении
указывай дату оригинального получения, а не показывай как текущие данные.

## Примеры

- examples/weather_live_response.json — один реальный успешный ответ.
- examples/weather_failure_response.json — реальный временный отказ соединения,
  строго без выдуманных значений.
- examples/weather_archive_response.json — сохранённая командная выгрузка Эри, 6 ч.
- examples/weather_live_acceptance.json — 11 реальных снимков итоговой live-проверки.
- TEST_REPORT.md — проверочная матрица и фактические результаты.

Временные сбои сети — нормальный рабочий сценарий, обработан в модуле.
Оставшееся за проектом после передачи: совместная интеграция с water/risk, общая
история и уведомления, проверка UI. Это вне погодного задания Яши.
