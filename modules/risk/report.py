"""Локальный автономный отчёт по одному входному файлу."""
from html import escape


def render(results, diagnostics, cfg):
    labels = {"unknown": "Нет оценки", "routine": "Без сигнала",
              "watch": "Проверить", "priority": "В первую очередь"}
    body = []
    levels = {"high": "Высокое", "medium": "Среднее", "low": "Низкое"}
    for result, detail in zip(results, diagnostics, strict=True):
        r, risk = result["request"], result["risk"]
        data = detail["diagnostics"]
        status = risk["status"]
        notes = " ".join(risk["reasons"])
        q = data["data_quality"]
        age = q["latest_usable_age_hours"]
        water = (f"Наблюдений воды — {q['water_observations']}. Последнее {age:g} ч назад."
                 if age is not None else "Нет пригодных наблюдений воды.")
        limits = escape(" ".join(q["limitations"]))
        weather = data["weather"]
        body.append(f"""<tr><td><b>{escape(r['reservoir_id'])}</b><br>
        <small>{escape(r['as_of'])} · {risk['mode']}</small></td>
        <td><strong class="{status}">{labels[status]}</strong></td>
        <td>{escape(notes)}</td>
        <td class="quality"><b>{levels[q['level']]}</b><br><small>{water} {limits}</small></td>
        <td>{q['weather_coverage']:g}%<br><small>{weather['complete_hours']} / {weather['expected_hours']} ч</small></td></tr>""")
    return f"""<!doctype html><html lang="ru"><meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>AlgaDoc · Проверка наблюдений</title>
    <style>
    body{{background:#f1f6f7;color:#153946;font:16px/1.5 system-ui;margin:5% auto;padding:0 4%;max-width:1150px}}
    section{{overflow:auto;border-radius:14px;background:white}}table{{border-collapse:collapse;width:100%}}
    td,th{{text-align:left;padding:16px;border-bottom:1px solid #e0e9ed;vertical-align:top}}
    th{{background:#153946;color:white}}td:first-child,td:last-child{{white-space:nowrap}}
    small{{color:#526975}}strong{{display:inline-block;border-radius:9px;padding:4px 9px;white-space:nowrap}}
    .watch{{background:#fff0bc}}.priority{{background:#ffd5ce}}.routine{{background:#c7f3e0}}
    .unknown{{background:#e6eaf0}}h1{{line-height:1.1}}.quality{{min-width:190px}}
    </style><header>AL​GADOC &nbsp; / &nbsp; МОНИТОРИНГ УЧАСТКОВ</header>
    <h1>Какие наблюдения проверить?</h1>
    <p>Пробные пороги NDCI для спутниковых данных — уровень ≥ {cfg['ndci_level']} и рост ≥ {cfg['ndci_increase']}.
    Учебные отметки обрабатываются отдельно.</p>
    <p>Качество показывает полноту и свежесть входных данных на момент оценки.
    Процент погоды — доля часов со всеми четырьмя показателями. Это не вероятность цветения.</p>
    <section><table><thead><tr><th>Точка и время UTC</th><th>Срочность</th><th>Объяснение</th>
    <th>Качество данных</th><th>Погода</th></tr></thead><tbody>{''.join(body)}</tbody></table></section>
    <p>Отсутствие сигнала не исключает цветение. По этим данным нельзя судить о токсинах или безопасности воды.</p></html>"""
