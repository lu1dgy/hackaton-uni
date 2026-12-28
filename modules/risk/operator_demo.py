"""Generate the four offline examples for the globe."""
import json
from .dashboard import HERE, evaluate


def examples():
    request = dict(reservoir_id="demo-01", lat=32.82, lon=35.59, horizon_hours=24,
                   as_of="2026-12-27T09:00:00Z", site_id="A", filter_id="F1")
    common = dict(reservoir_id="demo-01", site_id="A", mode="simulation",
                  observed_at="2026-12-27T06:00:00Z", available_at="2026-12-27T08:00:00Z",
                  valid_until="2026-12-27T12:00:00Z")
    sample = dict(common, source="Проба S1", original_name="Учебный вид A",
                  method="Микроскопия", location="Водозабор A", depth_m=2, taxon_id="demo-a")
    ref = dict(mode="simulation", taxon_id="demo-a", scientific_name="Учебный вид A",
               cell_diameter_um="4-6", colony_diameter_um="60-90")
    lab = dict(common, source="Лаборатория L1", analyte="Микроцистин-LR",
               fraction="Растворённая", result="measured", qualifier="Обнаружено",
               method="LC-MS/MS", value=0.3, unit="мкг/л", lod=0.1)
    log = dict(common, filter_id="F1", source="Контроллер F1", inlet=3, outlet=2.8,
               unit="bar", flow_m3h=100, volume_m3=500, wash_causes=["timer"])
    normal = dict(log, observed_at="2026-12-26T06:00:00Z", available_at="2026-12-26T07:00:00Z",
                  valid_until="2026-12-26T12:00:00Z", normal_shift=True)
    cases = [
        ("Высокий NDCI", 0.2, [], [], []),
        ("Обнаружение в пробе", 0.02, [], [lab], []),
        ("Плановая промывка", 0.02, [sample],
         [dict(lab, result="below_lod", qualifier="<0.1", value=None)], [normal, log]),
        ("Осмотр фильтра", 0.02, [], [], [normal, dict(log, outlet=2.2, controller_alert=True,
                                                   wash_causes=["timer", "pressure"])])
    ]
    for title, value, samples, labs, logs in cases:
        observations = [dict(metric="ndci", unit="1", valid_pixels=25, total_pixels=25,
                             observed_at=f"2026-12-{day}T05:00:00Z", value=v)
                        for day, v in [(22, 0.01), (27, value)]]
        inputs = dict(request=request, weather=None,
                      water=dict(mode="simulation", source="demo", available_at=request["as_of"],
                                 observations=observations),
                      operator=dict(site_id="A", samples=samples, lab_results=labs,
                                    filter_log=logs, catalog=[ref]))
        response = evaluate(inputs)
        yield dict(mode="simulation", scenario=title, inputs=inputs,
                   output={k: response[k] for k in ("request", "risk", "data_quality", "operator_checks")})


if __name__ == "__main__":
    (HERE / "examples/AlgaDoc-checks.json").write_text(
        json.dumps(list(examples()), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
