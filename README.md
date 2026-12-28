# AlgaDoc

Атлас озёр и водохранилищ для раннего предупреждения о риске цветения воды. Проект команды на BGU Climate Hackathon.

[Запустить AlgaDoc на Mac](design/AlgaDoc.command) · [Инструкция](design/globe/README.md) · [Глобус офлайн](design/AlgaDoc.html) · [Брендбук](design/BRANDBOOK.html) · [Деморолик](design/AlgaDoc.mp4)

Локальная версия открывается по адресу [127.0.0.1:8123](http://127.0.0.1:8123/). В режиме **Live** выберите точку на озере. Вода поступает из Sentinel-2, прогноз погоды на 24 часа из Open-Meteo. Модель определяет очерёдность проверки по спутниковому индексу NDCI. **Set up monitoring** сохраняет точку и включает подписку. Сервер проверяет её и при закрытой вкладке, пока компьютер работает. В атласе доступны уведомления, журнал действий и отчёт. [Ночная проверка](tests/AlgaDoc-2026-12-27/AlgaDoc-night.md). [Как работают модули и архив](design/globe/BACKEND.md).

[Описание проекта](HACKATHON.md) · [План команды](PLAN.md) · [Задания и данные](AlgaDoc-team.zip)

[Перенос органики по рекам](design/AlgaDoc.html#outlook/transport) · [Проба и фильтр водозабора](design/AlgaDoc.html#outlook/intake) · [Морские наблюдения и погода](design/AlgaDoc.html#coastal) · [Проверка данных AlgaDoc](modules/outlook/AlgaDoc-intake.md)
