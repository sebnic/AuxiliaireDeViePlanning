from calendar import monthrange
from datetime import datetime
from zoneinfo import ZoneInfo

from planning_aux.cli import main as sync


TIME_ZONE = ZoneInfo("Europe/Paris")


def scheduled_month(now: datetime) -> str:
    """Mois visé par la dernière échéance mensuelle de 18 h à Paris."""
    if now.utcoffset() is None:
        raise ValueError("La date de planification doit avoir un fuseau horaire.")
    local = now.astimezone(TIME_ZONE)
    deadline = datetime(
        local.year, local.month, monthrange(local.year, local.month)[1],
        18, tzinfo=TIME_ZONE,
    )
    if local < deadline:
        return local.strftime("%Y-%m")
    year = local.year + (local.month == 12)
    month = local.month % 12 + 1
    return f"{year:04d}-{month:02d}"


def main() -> int:
    month = scheduled_month(datetime.now(TIME_ZONE))
    return sync(["--planning", "tous", "--month", month])


if __name__ == "__main__":
    raise SystemExit(main())
