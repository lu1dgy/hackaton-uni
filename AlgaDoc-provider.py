"""AlgaDoc. Временное подключение к локальному серверу для проверки совместимости."""
from datetime import datetime, timedelta
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from modules.risk import assessment as calculate_assessment
from modules.risk import operator_checks


def assessment(request, weather, water):
    payload = calculate_assessment(request, weather, water)
    result = payload["risk"]
    # Выполняется только для живого запроса, если нет действующей оценки.
    # Окно показа причины относится лишь к сообщению об отсутствии данных.
    now = datetime.fromisoformat(request["as_of"])
    if (result["mode"] == "live" and result["status"] == "unknown"
            and datetime.fromisoformat(result["valid_until"]) == now):
        retry = now + timedelta(minutes=10)
        result = dict(result, valid_until=retry.isoformat().replace("+00:00", "Z"))
        result["limitation"] += " 10 минут — срок показа причины отсутствия оценки."
    payload["risk"] = result
    return payload


def risk(request, weather, water):
    """Совместимость с сервером, ожидающим только шесть полей."""
    return assessment(request, weather, water)["risk"]
