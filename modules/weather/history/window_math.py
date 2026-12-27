"""Shared, site-independent daily window and prior-year reference mathematics."""
import calendar
import math
from datetime import timedelta
from statistics import fmean, median

FIELDS = ("air_temp_c", "wind_m_s", "wind_from_deg", "precip_mm", "shortwave_w_m2")
SCALARS = ("air_temp_c", "wind_m_s", "precip_mm", "shortwave_w_m2")
HOUR = timedelta(hours=1)
CALM = 1e-9


def aggregate(rows, hours):
    """rows is a sequence of mappings for available timestamps; no zero imputation."""
    vals = {f: [r[f] for r in rows if r.get(f) is not None] for f in FIELDS}
    counts = {f: len(v) for f, v in vals.items()}
    summary = {f: (sum(vals[f]) if f == "precip_mm" else fmean(vals[f]))
               if counts[f] == hours else None for f in SCALARS}
    moving = [(math.radians(r["wind_from_deg"]), r["wind_m_s"]) for r in rows
              if r.get("wind_from_deg") is not None and r.get("wind_m_s") is not None
              and r["wind_m_s"] > CALM]
    resolved = sum(r.get("wind_m_s") is not None and
                   (r["wind_m_s"] <= CALM or r.get("wind_from_deg") is not None) for r in rows)
    speed_sum = sum(v for _, v in moving)
    x = sum(v * math.sin(a) for a, v in moving)
    y = sum(v * math.cos(a) for a, v in moving)
    direction = None
    if resolved == hours and moving and math.hypot(x, y) > CALM * speed_sum:
        direction = math.degrees(math.atan2(x, y)) % 360
        if abs(direction - 360) < 1e-9:
            direction = 0.0
    summary["wind_from_deg"] = direction
    status = {f: "complete" if counts[f] == hours else "missing" for f in SCALARS}
    status["wind_from_deg"] = ("missing" if resolved != hours else
                               "undefined_resultant" if direction is None else "complete")
    return {"summary": summary, "present_by_field": counts, "status_by_field": status,
            "vector_hours": resolved, "moving_vector_hours": len(moving)}


def prior_reference(get_window, end, hours, start_year, cache):
    """Only strictly prior years, same month/hour; complete month per field, equal years.

    get_window(end,hours) -> scalar summary; round day-level scalars to 6 decimals
    to preserve the canonical published CSV convention.
    """
    months = {f: {} for f in SCALARS}
    counts = {f: {} for f in SCALARS}
    for year in range(start_year, end.year):
        key = (year, end.month, end.hour, hours)
        if key not in cache:
            days = calendar.monthrange(year, end.month)[1]
            values = {f: [] for f in SCALARS}
            for d in range(1, days + 1):
                w = get_window(end.replace(year=year, day=d), hours)
                for f in SCALARS:
                    if w[f] is not None:
                        values[f].append(round(w[f], 6))
            cache[key] = ({f: median(v) for f, v in values.items() if len(v) == days},
                          {f: len(v) for f, v in values.items()})
        med, coverage = cache[key]
        for f in SCALARS:
            counts[f][str(year)] = coverage[f]
            if f in med:
                months[f][str(year)] = med[f]
    return {f: {"reference_median": median(list(months[f].values())) if months[f] else None,
                "comparison_years": len(months[f]), "complete_days_by_year": counts[f],
                "included_years": list(months[f])} for f in SCALARS}
