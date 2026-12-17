"""AllCPP wall-clock input is Beijing time, independent of the host timezone."""
from datetime import datetime, timedelta, timezone
import math

BEIJING = timezone(timedelta(hours=8), "Beijing")
SALE_TIME_FORMAT = "%Y-%m-%d %H:%M:%S"


def parse_beijing_sale_time(value: str) -> float:
    return datetime.strptime(value, SALE_TIME_FORMAT).replace(tzinfo=BEIJING).timestamp()


def sale_timestamp_seconds(value) -> float:
    """Require a plausible API epoch in milliseconds; never silently start now."""
    if isinstance(value, bool):
        raise ValueError("sellStartTime must be an epoch in milliseconds")
    try:
        milliseconds = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError("Missing or invalid sellStartTime (expected epoch milliseconds)") from exc
    if not math.isfinite(milliseconds) or not 1e12 <= milliseconds < 1e13:
        raise ValueError("Missing or invalid sellStartTime (expected epoch milliseconds)")
    return milliseconds / 1000
