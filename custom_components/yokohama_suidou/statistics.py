"""Publish meter readings as Energy Dashboard statistics.

Each reading becomes one bar holding the whole period's amount, on the day the meter was read.
"""

from __future__ import annotations

from datetime import date, datetime, time
from zoneinfo import ZoneInfo

from homeassistant.components.recorder import get_instance
from homeassistant.components.recorder.models import (
    StatisticData,
    StatisticMeanType,
    StatisticMetaData,
)
from homeassistant.components.recorder.statistics import async_add_external_statistics
from homeassistant.const import UnitOfVolume
from homeassistant.core import HomeAssistant, callback

from .const import DOMAIN
from .parser import Reading

_JST = ZoneInfo("Asia/Tokyo")


def statistic_ids(entry_id: str) -> tuple[str, str]:
    """Return the usage and cost statistic IDs, which never contain the customer number."""
    key = entry_id.lower()
    return f"{DOMAIN}:{key}_usage", f"{DOMAIN}:{key}_cost"


@callback
def async_publish(
    hass: HomeAssistant, entry_id: str, readings: list[Reading], *, rebuild: bool = False
) -> None:
    """Write every reading. Existing rows are overwritten, so corrections carry through.

    `rebuild` clears the series first, for when a reading's date changed and its old row would
    otherwise be left behind.
    """
    if not readings:
        return
    usage_id, cost_id = statistic_ids(entry_id)
    if rebuild:
        async_clear(hass, entry_id)
    async_add_external_statistics(
        hass,
        StatisticMetaData(
            mean_type=StatisticMeanType.NONE,
            has_sum=True,
            name="Yokohama Suidou water usage",
            source=DOMAIN,
            statistic_id=usage_id,
            unit_class="volume",
            unit_of_measurement=UnitOfVolume.CUBIC_METERS,
        ),
        _rows([(item.end, item.usage_m3) for item in readings], readings[0].start),
    )
    async_add_external_statistics(
        hass,
        StatisticMetaData(
            mean_type=StatisticMeanType.NONE,
            has_sum=True,
            name="Yokohama Suidou water cost",
            source=DOMAIN,
            statistic_id=cost_id,
            unit_class=None,
            unit_of_measurement="JPY",
        ),
        _rows([(item.end, item.total_yen) for item in readings], readings[0].start),
    )


@callback
def async_clear(hass: HomeAssistant, entry_id: str) -> None:
    """Delete both statistics."""
    get_instance(hass).async_clear_statistics(list(statistic_ids(entry_id)))


def _rows(values: list[tuple[date, int]], first_start: date) -> list[StatisticData]:
    # A zero row where the first period began gives the first bar something to be measured from.
    rows = [StatisticData(start=_noon(first_start), state=0, sum=0)]
    total = 0
    for day, value in values:
        total += value
        rows.append(StatisticData(start=_noon(day), state=value, sum=total))
    return rows


def _noon(day: date) -> datetime:
    """Return noon in Japan, which falls on the same date in nearby time zones."""
    return datetime.combine(day, time(12), _JST)
