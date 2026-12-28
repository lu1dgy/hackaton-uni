"""Общий контракт AlgaDoc, Python 3.11+."""
from typing import Literal, TypedDict

Mode = Literal["live", "archive", "simulation"]
Status = Literal["routine", "watch", "priority", "unknown"]

class Risk(TypedDict):
    mode: Mode
    status: Status
    valid_until: str
    reasons: list[str]
    limitation: str
    action_id: str

FIELDS = ("air_temp_c", "wind_m_s", "precip_mm", "shortwave_w_m2")
