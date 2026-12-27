# Передача Саше: Weather Module

Модуль принимает общий `request` с `reservoir_id`, `lat`, `lon`, `as_of`,
`horizon_hours`, получает почасовой прогноз Open-Meteo, возвращает блок
`weather` и сохраняет полный JSON для offline-чтения.

## Подключение
```python
from modules.weather import WeatherService
weather_service = WeatherService()
weather = weather_service.fetch(request)       # блок weather
result = weather_service.fetch_result(request) # request + weather
saved = weather_service.load_saved(request["reservoir_id"])
```

Зависимости: Python 3.11+, только стандартная библиотека.

## Важные ограничения
- Это прогноз погоды, не наблюдения метеостанции.
- `observations` всегда пустой список.
- Нет измерений качества воды или токсинов.
- `issued_at` равен null: Open-Meteo не возвращает время выпуска прогноза.
- Отсутствующие значения остаются null и отмечаются в `missing_fields`.
- Присланные сценарии before/alert/missing — симуляционные фикстуры, не фактические данные.

## Проверка
```bash
python -m unittest discover -s tests -v
python -m modules.weather.cli --request examples/request.json
```
Unit-тесты работают без интернета. Live API smoke test не подтверждён в среде сборки;
его нужно выполнить из среды команды с интернетом.
