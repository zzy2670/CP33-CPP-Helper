# -*- coding: utf-8 -*-
"""Sale schedules use Beijing UTC+8; persisted targets remain Unix seconds."""
from datetime import datetime, timedelta, timezone
import math


BEIJING = timezone(timedelta(hours=8), "UTC+8")


def sale_timestamp(value) -> float:
    """Accept seconds, milliseconds or ISO dates; naïve dates mean Beijing."""
    if value in (None, "", 0, "0"):
        return 0
    try:
        numeric = float(value)
    except (TypeError, ValueError):
        numeric = None
    if numeric is not None:
        if not math.isfinite(numeric) or numeric <= 0:
            raise ValueError("Invalid sale timestamp")
        return numeric / 1000 if numeric > 10_000_000_000 else numeric
    raw = str(value).strip().replace("/", "-")
    parsed = datetime.fromisoformat(raw)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=BEIJING)
    return parsed.timestamp()


def format_sale_time(timestamp) -> str:
    return datetime.fromtimestamp(timestamp, BEIJING).strftime("%Y-%m-%d %H:%M:%S") + " 北京时间 (UTC+8)"
