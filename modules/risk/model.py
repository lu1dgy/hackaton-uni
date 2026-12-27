"""Прототип отбора снимков для проверки. Пороги не калиброваны."""
from datetime import timedelta
from decimal import Decimal
from .validation import timestamp, number


def classify(samples, cfg):
    level, rise = cfg["ndci_level"], cfg["ndci_increase"]
    if not (number(level) and -1 <= level <= 1 and number(rise) and 0 < rise <= 2):
        raise ValueError("Проверьте пороги NDCI")
    newest = samples[0]
    current = newest["value"]
    high = current >= level
    reasons = [f"NDCI {current:.5f} на {newest['observed_at'][:10]} "
               f"({newest['age_hours']} ч назад). Порог уровня {level:g}."]
    delta = None
    rising = None
    if len(samples) > 1:
        old = samples[1]
        change = Decimal(str(current)) - Decimal(str(old["value"]))
        delta = float(change)
        rising = change >= Decimal(str(rise))
        reasons.append(f"На {old['observed_at'][:10]} NDCI был {old['value']:.5f}. "
                       f"Изменение {delta:+.5f}, порог роста +{rise:g}.")
    if high and rising:
        status = "priority"
        reasons.append("Оба порога достигнуты. Проверить участок в первую очередь.")
    elif high or rising:
        status = "watch"
        reasons.append("Достигнут порог уровня." if high else "Достигнут порог роста.")
    elif rising is None:
        status = "unknown"
        reasons.append("Для оценки изменения нужен второй пригодный снимок.")
    else:
        status = "routine"
        reasons.append("Ни один порог не достигнут.")
    return status, reasons, {"level_hit": high, "rise_hit": rising, "delta_ndci": delta}


def validity(samples, cfg, end):
    hours = cfg["max_observation_age_hours"]
    if hours is None:
        return end
    return min(end, timestamp(samples[0]["observed_at"]) + timedelta(hours=hours))
