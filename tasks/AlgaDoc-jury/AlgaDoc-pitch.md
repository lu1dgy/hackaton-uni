# AlgaDoc · A water check before irrigation

**4 минуты, 441 английских слов.** Цель на репетиции — 3:52 с переключением сценария. Оставьте восемь секунд запаса. Не называйте экономию или предотвращённые засоры без журналов смены.

Откройте [Afek](https://algadoc.vercel.app/AlgaDoc-operator.html?site=afek) и [сравнение расписаний](https://algadoc.vercel.app/AlgaDoc-operator.html#timing) в отдельных вкладках. Резерв без интернета — [AlgaDoc-operator.html](../../design/AlgaDoc-operator.html). Выберите Afek, 120 минут и **6 h drill**. Во время пятого слайда переключите на **1 h drill**, затем вернитесь к презентации. Если экран недоступен, оба исхода есть на слайде. Даты и часы в работающем примере зависят от компьютера. [Регламент по ссылкам организаторов](AlgaDoc-rules.md).

## 00:00–00:20 · The operator

Imagine that the next irrigation cycle starts in six hours. You need two hours to inspect the intake and the filter. If the water changes this morning, will anyone notice in time? That is the question we built AlgaDoc to answer.

## 00:20–00:55 · The documented problem

In northern Israel, Maagrey Asher manages reservoirs of treated wastewater for irrigation. A bloom can clog filters and interrupt delivery to farms. We checked 93 reports across 13 reservoirs. In the 92 with both dates, the median gap was eight days. We do not know when the operator received them. See how the dates at Afek differ even between nutrients and suspended solids. What changed at the intake this morning?

## 00:55–01:25 · The climate scenario

Super El Niño can shift heat and rainfall. Runoff can carry nutrients into a reservoir. To test our warning, we matched 8,940 pairs of dates on 925 lakes using NOAA’s climate index. During the warm episode the one-day model caught 23 percent of crossings. That is too few to replace routine checks. In Israel the local climate response also varies.

## 01:25–01:58 · Forecast evidence

Our atlas estimates the chance of high chlorophyll in a particular week. In regions outside training, we compared satellite forecasts with each lake’s seasonal history. For weeks starting fourteen days ahead, the model reduced probability error by four percent. At thirty days, the reduction was similar. We used these 2022 tests to choose the model. A test on a different satellite product in 2023 and 2024 failed.

## 01:58–02:36 · Afek, live or offline

Let’s go back to Afek. The operator enters the next irrigation time and the time needed to collect, test and review a sample. At eight, with irrigation at two, a two-hour check leaves four hours to spare. Move irrigation to nine and the same check falls an hour short. That is a scheduling calculation. A local operator still decides what to do under site procedures.

## 02:36–03:21 · Actual readings, simulated shifts

We replayed US intake readings with a one-hour delay. Of 42 requests, 15 were false. Just eight sustained rises lasted long enough for a complete daily comparison. Median gain was two hours. With four reviews, it was zero. Would that change the decision? For a hypothetical eight o’clock irrigation, six of those eight checks could finish only with the alert. That was the best of 24 schedules. At two in the afternoon, both methods worked for all eight.

## 03:21–03:52 · A measurable pilot

We want one irrigation operator to test AlgaDoc alongside routine checks. Log when each team notices a change, whether the check finishes before irrigation, and how much extra work it takes. Keep high chlorophyll, confirmed blooms, toxin tests and filter blockages separate. The goal is simple. Give the operator enough time to check the intake before farmers need the water.

## Дополнительная минута финала

После шестого слайда откройте [пример Maumelle](https://algadoc.vercel.app/AlgaDoc-operator.html#deadlineStudy). При проверке в 07:00, задержке один час и длительности анализа 120 минут покажите два гипотетических полива. В 08:00 только по ранней заявке успели бы в шести парах, ещё в двух не успел бы никто. В 14:00 оба подхода успевают во всех восьми парах. Из 24 времён старта девять дают преимущество заявкам, в пятнадцати разницы нет. Утренний пример даёт максимальный эффект. Нельзя выдавать его за типичное расписание. [Правила расчёта](../AlgaDoc-alerts/AlgaDoc-irrigation-time.md).

Here is one example you can verify. On June 13, 2025, the local sensor read 2.19, 2.10 and 2.09 relative fluorescence units. Its reference year was 2023, with a threshold of 2.07. The second reading triggered the simulated request. Only the third confirmed persistence. With daily review, fifteen sustained changes had already faded by the next check, and four lacked complete follow-up. We excluded both groups from the timing comparison. A site with frequent checks may have little to gain from our alerts. This is why we ask about the operator’s schedule before proposing a pilot.

## Questions we expect

**Why keep repeat alerts?** [At Lynchburg Reservoir](https://algadoc.vercel.app/AlgaDoc-operator.html#stationAlerts), the morning forecast was wrong. The evening update caught the rise. We grouped 1,127 simulated alerts into 468 cards. Muting updates would have lost 18 of 36 detections. Grouping leaves the false forecasts visible. [Model comparison](https://algadoc.vercel.app/AlgaDoc-operator.html#modelComparison) · [Speaker notes](AlgaDoc-station-alerts.md)

**Can you predict a bloom tomorrow?** We do not issue that claim. In a separate hourly phycocyanin experiment, our 24-hour model detected 17 of 27 events in 2026 but generated 348 false alerts and five we could not verify. We kept it out of operations. The timing comparison detects a change that has already begun.

**What do the 4.0% and 4.2% measure?** They measure the relative reduction in the average squared error of a probability at two lead times. We subtracted the model’s Brier score from the seasonal score and divided by the seasonal score. The comparison used 2022 satellite data in regions outside training, and informed our choice of model. We still need an independent prospective test. The outcome is high chlorophyll over a week. A toxin result requires a separate assay.

**What is new for operators?** Water and weather dashboards show observations. AlgaDoc connects each dated result to the next irrigation deadline, checks whether the site has enough time for a sample and records the outcome for comparison with routine review.

**Can we test our own intake?** Yes. Open [Test a sensor](https://algadoc.vercel.app/AlgaDoc-operator.html#sensorReplay) and run the USGS example. Set the schedule to your site’s routine hours before testing a local file. AlgaDoc replays one channel in the browser without uploading readings. It reports false requests and incomplete records alongside the time gained or lost. The [pilot log](https://algadoc.vercel.app/AlgaDoc-operator.html#pilot) measures what actually happens on subsequent shifts.

**Can you identify the algae?** The atlas covers 89 taxa. A catalogue entry does not establish presence at an intake. Only local observations support that claim. Toxins require their own assay and filter obstruction requires operational evidence.

**What if the satellite cannot resolve the reservoir?** Use the dated local tests and the intake checklist. The app leaves the missing evidence visible. A nearby lake cannot substitute for that reservoir.

**How will this help farmers and the environment?** The pilot will record missed irrigation, interruption minutes, repeat trips, and water used for cleaning if metered. We will report those alongside extra checks, including zero benefit.

**What did AI do?** We used ChatGPT and Codex for development, data checks and the pitch. Inspect the dated lab reports, individual USGS events and test results through the links below.

Перед выступлением добавьте в раскрытие остальные инструменты, если команда ими пользовалась.

## Три минуты с ментором

Сначала узнайте роль собеседника. Разговор с ментором учитывайте отдельно от интервью со сменным оператором. Попросите разрешение записать обезличенный ответ. Не подсказывайте цифры из демонстрации.

1. “Tell me about the last time the intake changed before irrigation. Who noticed it, at what time, and what did the crew do?”
2. “How often do you check the intake? How long does a usable result take? Who can change the irrigation plan?”
3. Дайте открыть Afek. “When is the latest you could start this check? What would you do if you had one hour left?”
4. “Which result would justify an extra trip? What false alarm rate would make you stop using the tool? Is there an anonymized log we could compare against?”

Зафиксируйте роль, время проверки, длительность анализа, действие, ошибку при выполнении задания и согласие на цитату. Для подтверждения полезности нужны исходы всех сопоставимых смен, включая дни без сигналов. Интервью подтверждает потребность, а снижение ущерба требует отдельной проверки.

## Как читать новые результаты

Слайд 4 зафиксирован для версии `457f0c8`. Откройте [сводку с точными значениями](https://algadoc.vercel.app/assets/AlgaDoc-checks.json) или [сравнение продуктов](https://algadoc.vercel.app/AlgaDoc-operator.html#weeklyComparison). На 14 дней в 127 водоёмах сравнили 600 недель, на 30 дней в 110 водоёмах сравнили 480 недель. В обоих случаях сезонный архив отставал на 1 458 дней. Модель видела только снимки возрастом 3–30 дней. Прогноз относится к превышению местного порога медианой доступных наблюдений за целевую неделю.

На тех же 600 неделях в версии `6de2c24` выигрыш составлял 3,2%. Серия пересчётов повлияла на выбор версии. В проверке с равным весом каждого из 29 географических блоков выигрыш устойчив для обоих горизонтов. При равном весе каждого озера 95%-й интервал на 14 дней включает ноль. Нельзя обещать такой выигрыш на отдельном водозаборе.

**Why mention Super El Niño?** We tested a historical warm episode, without assuming how severe a future event might be. The daily model used no climate labels as predictors. We matched dates after scoring using NOAA’s [Relative Oceanic Niño Index](https://www.cpc.ncep.noaa.gov/products/analysis_monitoring/enso/roni/). During the warm period, we identified 322 of 1,378 crossings, with 928 false alerts. Only 8,940 pairs had verified outcomes on both dates, and only 4,739 pairs had scores on both dates. These are separate from the weekly satellite comparison on the next slide. [Reproduce the comparison](https://algadoc.vercel.app/AlgaDoc-operator.html#enso).

**What happened when you tested newer water observations?** With a different satellite target, GLCD in 2023–24, adding Sentinel-3 increased error at 14 days from 0.14766 to 0.19245 in held-out regions. We rejected that model. We also tested our daily warning on 2,146 additional lakes without changing its thresholds. In new regions, assuming a three-day data delay, it found 2,547 of 13,248 transitions one day ahead. Only 24% of verifiable alerts were correct.

**Can you reproduce the intake result elsewhere?** Fifteen additional US sensor channels met the calendar requirement. Only one yielded paired events for daily review. At Winona Dam, just three of 27 sustained changes were comparable at 07:00. Twenty-two faded and two had missing follow-up. That is too little evidence for a general claim.

## Проверяемые источники

- [Задача 2.4](https://directrains.com/hackathon/workshop/en/water), [критерии](https://directrains.com/media/hackathon/opening/opening-ceremony.pdf#page=27), [климатический сценарий](https://directrains.com/hackathon/en/el-nino), [условия цветения по EPA](https://www.epa.gov/habs/what-causes-habs).
- [Отчёты Maagrey Asher](https://maagreyasher.co.il/דוחות-איכות-קולחים/), [измерения USGS](https://waterdata.usgs.gov/monitoring-location/USGS-072632996/), [протокол до расчёта](../AlgaDoc-alerts/AlgaDoc-intake-protocol.md), [проверяемые исходы](../../design/globe/assets/AlgaDoc-intake.json).
- [Контрольная версия модели](https://github.com/lu1dgy/hackaton-uni/blob/457f0c8/AlgaDoc-results-2026-12-28.md). Перед защитой сверьте с [текущей сборкой](https://algadoc.vercel.app/api/health) и [сводкой экспериментов](https://algadoc.vercel.app/AlgaDoc-benchmarks.json).
