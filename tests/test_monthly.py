from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import pytest

from planning_aux import monthly


@pytest.mark.parametrize(("when", "expected"), [
    ("2026-09-30T17:59:59", "2026-09"),
    ("2026-09-30T18:00:00", "2026-10"),
    ("2026-10-01T08:00:00", "2026-10"),
    ("2026-12-31T18:00:00", "2027-01"),
    ("2027-01-03T08:00:00", "2027-01"),
    ("2027-02-28T18:00:00", "2027-03"),
    ("2028-02-28T18:00:00", "2028-02"),
    ("2028-02-29T18:00:00", "2028-03"),
])
def test_month_for_deadline_and_catchup(when, expected):
    now = datetime.fromisoformat(when).replace(tzinfo=ZoneInfo("Europe/Paris"))
    assert monthly.scheduled_month(now) == expected


def test_deadline_is_evaluated_in_paris_not_host_timezone():
    assert monthly.scheduled_month(datetime(2026, 9, 30, 16, tzinfo=timezone.utc)) == "2026-10"
    with pytest.raises(ValueError, match="fuseau"):
        monthly.scheduled_month(datetime(2026, 9, 30, 18))


def test_monthly_command_selects_all_sources_and_propagates_failure(monkeypatch):
    class FixedDateTime(datetime):
        @staticmethod
        def now(tz):
            return datetime(2026, 9, 30, 18, tzinfo=tz)

    seen = []
    monkeypatch.setattr(monthly, "datetime", FixedDateTime)
    monkeypatch.setattr(monthly, "sync", lambda args: seen.append(args) or 2)
    assert monthly.main() == 2
    assert seen == [["--planning", "tous", "--month", "2026-10"]]
