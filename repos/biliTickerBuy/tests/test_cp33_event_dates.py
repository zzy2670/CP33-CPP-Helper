"""Event-day selection must use Beijing dates on a Romanian Windows host."""

from datetime import datetime, timedelta, timezone

import pytest

from tab import settings
from util.Constant import BEIJING_TZ


ROMANIA_WINTER_TZ = timezone(timedelta(hours=2))
D2_MIDNIGHT = int(datetime(2026, 12, 27, tzinfo=BEIJING_TZ).timestamp())


@pytest.fixture
def romanian_host(monkeypatch):
    # Windows lacks time.tzset(); model only the OS-local default conversion.
    class RomanianDatetime(datetime):
        @classmethod
        def fromtimestamp(cls, timestamp, tz=None):
            return super().fromtimestamp(
                timestamp, ROMANIA_WINTER_TZ if tz is None else tz
            )

    monkeypatch.setattr(settings, "datetime", RomanianDatetime)


def test_project_date_range_keeps_beijing_midnights(romanian_host):
    local_day = datetime.fromtimestamp(D2_MIDNIGHT, ROMANIA_WINTER_TZ).date()
    assert local_day.isoformat() == "2026-12-26"
    assert list(settings._iter_project_dates(D2_MIDNIGHT - 86400, D2_MIDNIGHT)) == [
        "2026-12-26",
        "2026-12-27",
    ]


@pytest.mark.parametrize("value", [D2_MIDNIGHT, D2_MIDNIGHT * 1000])
def test_numeric_event_date_uses_beijing_day(value, romanian_host):
    assert settings._normalize_date_string(value) == "2026-12-27"
    assert settings._screen_matches_date({"start_time": value}, "2026-12-27")
    assert not settings._screen_matches_date({"start_time": value}, "2026-12-26")


def test_text_date_keeps_supplied_calendar_day(romanian_host):
    assert settings._normalize_date_string("2026-12-27") == "2026-12-27"
    assert settings._normalize_date_string("2026-02-30") is None
