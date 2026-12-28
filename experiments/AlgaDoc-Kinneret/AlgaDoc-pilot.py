"""AlgaDoc. Retrospective evaluation on sampled days only, separate from Live.

Target: chlorophyll a (0–15 m) in the top fifth of training measurements.
This does not label blooms, onset, presence of a species, or toxins.
GEISHA credits, assumptions and limitations are in AlgaDoc-plan.md.
"""
import csv
import io
import math
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from zipfile import ZipFile

import numpy as np

HERE = Path(__file__).resolve().parent
ZIP = HERE.parents[1] / "tasks" / "AlgaDoc-history" / "AlgaDoc-Kinneret.zip"
DAY = timedelta(days=1)
HORIZONS = (1, 2, 3)
WEATHER = ("air_temp_c", "avg_wind_m_s", "wind_dir_deg", "rain_mm", "radiation_j_sec_m2")
VALIDATE, TEST = date(2007, 1, 1), date(2010, 1, 1)
RELEASE_LAG = 2  # sensitivity assumption, not documented laboratory turnaround


def read(z, series):
    with z.open(f"AlgaDoc-Kinneret/AlgaDoc-GEISHA-{series}.csv") as file:
        for row in csv.DictReader(io.TextIOWrapper(file, encoding="utf-8-sig")):
            assert row["lake"] == "Kinneret"
            yield datetime.strptime(row["date_dd_mm_yyyy"], "%d-%m-%Y").date(), row


def load():
    obs, weather = {}, {}
    with ZipFile(ZIP) as z:
        for day, row in read(z, "chemistry"):
            if row["variable"] != "chla_ug_l" or row["depth_m"] != "0-15" or row["stationid"] != "A":
                continue
            value = float(row["value"])
            if math.isfinite(value):
                assert day not in obs and value >= 0
                obs[day] = value
        for day, row in read(z, "weather"):
            fields = [float(row[k]) for k in WEATHER]
            if all(map(math.isfinite, fields)):
                assert day not in weather
                weather[day] = fields
    return obs, weather


def features(target, h, obs, weather):
    # Calendar cutoffs: the previous day's weather is assumed known at midnight.
    issue = target - h * DAY
    prev = max((d for d in obs if d + RELEASE_LAG * DAY <= issue), default=None)
    days = [issue - i * DAY for i in range(1, 8)]
    if not prev or (issue - prev).days > 35 or not all(d in weather for d in days):
        return None
    assert max(days) < issue < target and prev < issue
    temp, speed, angle, rain, sun = np.asarray([weather[d] for d in days]).T
    phase = 2 * math.pi * target.timetuple().tm_yday / 365.25
    # Seasonal terms, then previous measurement and age, then observed weather.
    x = [math.sin(phase), math.cos(phase), math.sin(2*phase), math.cos(2*phase),
         math.log1p(obs[prev]), (issue-prev).days, temp.mean(), speed.mean(),
         (speed*np.sin(np.radians(angle))).mean(), (speed*np.cos(np.radians(angle))).mean(),
         math.log1p(rain.sum()), sun.mean()]
    return issue, prev, x


def fit_score(x, y, train):
    # Fixed L2 regularization. All scaling, coefficients and intercept use only training years.
    sd = x[train].std(axis=0)
    z = (x - x[train].mean(axis=0)) / np.where(sd > 0, sd, 1.)
    a = np.column_stack((np.ones(len(x)), z))
    penalty = np.diag([0.] + [5.] * x.shape[1])
    beta = np.zeros(a.shape[1])
    for _ in range(50):
        p = 1 / (1 + np.exp(-np.clip(a[train] @ beta, -30, 30)))
        grad = a[train].T @ (p - y[train]) + penalty @ beta
        hess = (a[train].T * (p * (1-p))) @ a[train] + penalty
        step = np.linalg.solve(hess, grad)
        beta -= step
        if np.max(np.abs(step)) < 1e-9:
            break
    return 1 / (1 + np.exp(-np.clip(a @ beta, -30, 30)))


def write(name, entries):
    with (HERE / name).open("w", encoding="utf-8", newline="") as f:
        out = csv.DictWriter(f, fieldnames=list(entries[0]), lineterminator="\n")
        out.writeheader()
        out.writerows(entries)


def coverage_calendar():
    """Join keys for satellite and weather coverage only, never event labels."""
    rows = []
    with ZipFile(ZIP) as z, z.open("AlgaDoc-Kinneret/AlgaDoc-IOLR-2000-2020.csv") as f:
        for row in csv.DictReader(io.TextIOWrapper(f, encoding="utf-8-sig")):
            d = date.fromisoformat(row["Date"])
            value = row["Microcystis flos-aquae"]
            if not 2018 <= d.year <= 2020 or not value or not math.isfinite(float(value)):
                continue
            rows.append(dict(reservoir_id="kinneret", site_id="kinneret-tal-a", lat="32.82058",
                             lon="35.58735", weekly_reference_date=d,
                             **{f"check_date_minus_{h}d": d - h * DAY for h in HORIZONS},
                             use="coverage_only", availability="unknown"))
    assert len(rows) == len({r["weekly_reference_date"] for r in rows}) == 77
    write("AlgaDoc-coverage-dates.csv", rows)


def main():
    start = time.perf_counter()
    coverage_calendar()
    obs, weather = load()
    cases = {d: {h: features(d, h, obs, weather) for h in HORIZONS} for d in sorted(obs)}
    # Same sample dates at all horizons. Leave a gap for publication delay across periods.
    dates = [d for d, samples in cases.items() if all(samples.values()) and
             all(not (b - (max(HORIZONS)+RELEASE_LAG)*DAY <= d < b) for b in (VALIDATE, TEST))]
    train = np.array([d < VALIDATE for d in dates])
    val = np.array([VALIDATE <= d < TEST for d in dates])
    test = np.array([TEST <= d for d in dates])
    values = np.array([obs[d] for d in dates])
    cut = float(np.quantile(values[train], 0.80))
    y = values >= cut
    print("Samples, usable, train, validation, test:", len(obs), len(dates), train.sum(), val.sum(), test.sum())
    print("Exploratory cutoff (ug/L), high samples in test:", cut, y[test].sum())
    results, predictions = [], []
    for h in HORIZONS:
        x = np.asarray([cases[d][h][2] for d in dates])
        previous_high = np.array([obs[cases[d][h][1]] >= cut for d in dates])
        models = {"base_rate": np.full(len(dates), y[train].mean()),
                  "repeat_last": previous_high.astype(float),
                  "season": fit_score(x[:, :4], y, train),
                  "season_last": fit_score(x[:, :6], y, train),
                  "season_last_weather": fit_score(x, y, train)}
        for name, p in models.items():
            # Example alert load on validation dates. No test scores used to set the cutoff.
            threshold = float(np.quantile(p[val], .80)) if name.startswith("season") else .5
            alert = p >= threshold
            for period in ["all", "2010", "2011", "2012"]:
                m = test if period == "all" else np.array([str(d.year)==period for d in dates])
                results.append(dict(horizon_calendar_days=h, period=period, model=name, n=int(m.sum()),
                    proxy_cutoff_ug_l=round(cut,6), brier=round(float(np.mean((p[m]-y[m])**2)),6),
                    alert_cutoff=round(threshold,6), hits=int((alert & y & m).sum()),
                    false_alerts=int((alert & ~y & m).sum()), missed=int((~alert & y & m).sum()),
                    high_after_lower=int((~previous_high & y & m).sum()),
                    detected_after_lower=int((~previous_high & alert & y & m).sum()),
                    false_after_lower=int((~previous_high & alert & ~y & m).sum())))
            r=results[-4]
            print(h, name, r["brier"], r["hits"], r["false_alerts"], r["missed"], r["detected_after_lower"], "/", r["high_after_lower"])
            for i in np.flatnonzero(test):
                d = dates[i]
                issue, prev, _ = cases[d][h]
                predictions.append(dict(model=name, horizon_calendar_days=h, issued_date_assumed=issue,
                    latest_weather_date=issue-DAY, previous_sample_date=prev, previous_chla_ug_l=obs[prev],
                    target_date=d, actual_chla_ug_l=obs[d], proxy_high=int(y[i]),
                    score=round(float(p[i]),6), alert=int(alert[i])))
    write("AlgaDoc-scores.csv",results)
    write("AlgaDoc-holdout.csv",predictions)
    print(f"Elapsed {time.perf_counter()-start:.2f}s")


if __name__ == "__main__":
    main()
