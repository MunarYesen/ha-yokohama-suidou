"""Setup, statistics, sparing sign-ins and removal inside Home Assistant."""

import logging
from datetime import UTC, date, datetime, timedelta

import pytest
from homeassistant.components.energy.data import async_get_manager
from homeassistant.components.energy.validate import async_validate
from homeassistant.components.recorder import get_instance
from homeassistant.components.recorder.statistics import (
    list_statistic_ids,
    statistics_during_period,
)
from homeassistant.config_entries import ConfigEntryState
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import async_fire_time_changed
from pytest_homeassistant_custom_component.components.recorder.common import (
    async_wait_recording_done,
)

from custom_components.yokohama_suidou.const import DOMAIN
from custom_components.yokohama_suidou.coordinator import issue_id, merge
from custom_components.yokohama_suidou.parser import Page, parse_readings
from custom_components.yokohama_suidou.statistics import statistic_ids

from .site import LOGIN, MIDDLE, NEWEST, NUMBER, OLDEST, rate_page

pytestmark = pytest.mark.usefixtures("ready")


async def start(hass, entry) -> None:
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


async def later(hass, freezer, delay: timedelta) -> None:
    freezer.tick(delay)
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done(wait_background_tasks=True)


async def bars(hass, entry, index: int = 0) -> list[tuple[date, float]]:
    """Return the non-zero daily bars as the Energy Dashboard computes them."""
    await async_wait_recording_done(hass)
    statistic = statistic_ids(entry.entry_id)[index]
    rows = await get_instance(hass).async_add_executor_job(
        statistics_during_period,
        hass,
        datetime(2026, 1, 1, tzinfo=UTC),
        None,
        {statistic},
        "day",
        None,
        {"change"},
    )
    return [
        (dt_util.utc_from_timestamp(row["start"]).date(), row["change"])
        for row in rows.get(statistic, [])
        if row["change"]
    ]


async def test_one_bar_per_meter_reading(hass, site, entry) -> None:
    await hass.config.async_set_time_zone("UTC")
    await start(hass, entry)
    assert entry.state is ConfigEntryState.LOADED
    days = [date(2026, 7, 8), date(2026, 9, 7), date(2026, 11, 10)]
    assert await bars(hass, entry) == list(zip(days, [11, 27, 24], strict=True))
    assert await bars(hass, entry, 1) == list(zip(days, [2400, 6200, 5500], strict=True))
    found = await get_instance(hass).async_add_executor_job(list_statistic_ids, hass)
    units = {
        row["statistic_id"]: row["statistics_unit_of_measurement"]
        for row in found
        if row["source"] == DOMAIN
    }
    assert units == dict(zip(statistic_ids(entry.entry_id), ["m³", "JPY"], strict=True))


async def test_sensors(hass, site, entry) -> None:
    await start(hass, entry)
    registry = er.async_get(hass)
    states = {
        item.unique_id.removeprefix(f"{entry.entry_id}_"): hass.states.get(item.entity_id)
        for item in er.async_entries_for_config_entry(registry, entry.entry_id)
    }
    assert states["latest_usage"].state == "24"
    assert states["latest_bill"].state == "5500"
    assert float(states["daily_average"].state) == 375
    assert states["last_reading"].state == "2026-11-10"
    assert len(states) == 5


async def test_private_details_stay_private(hass, site, entry, caplog) -> None:
    caplog.set_level(logging.DEBUG)
    await start(hass, entry)
    shown = [f"{s.entity_id} {s.name} {s.attributes} {s.state}" for s in hass.states.async_all()]
    logs = [r.getMessage() for r in caplog.records if DOMAIN in r.name or DOMAIN in r.getMessage()]
    for secret in (NUMBER, LOGIN["password"]):
        assert not any(secret in line for line in [*shown, *logs, *statistic_ids(entry.entry_id)])


async def test_signs_in_about_once_a_day_and_not_on_restart(hass, site, entry, freezer) -> None:
    await start(hass, entry)
    assert site.sign_ins == 1
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert site.sign_ins == 1
    for _ in range(12):
        await later(hass, freezer, timedelta(hours=6, minutes=1))
    assert site.sign_ins == 4


async def test_rejected_login_is_never_sent_again(hass, site, entry, freezer) -> None:
    entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(entry, data={**entry.data, "password": "wrong"})
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.SETUP_ERROR
    for _ in range(3):
        await hass.config_entries.async_reload(entry.entry_id)
        await later(hass, freezer, timedelta(days=1))
    assert site.sign_ins == 1
    flows = hass.config_entries.flow.async_progress()
    assert [flow["context"]["source"] for flow in flows] == ["reauth"]

    result = await hass.config_entries.flow.async_configure(flows[0]["flow_id"], LOGIN)
    await hass.async_block_till_done()
    assert result["reason"] == "reauth_successful"
    assert entry.state is ConfigEntryState.LOADED


async def test_login_refused_while_running_asks_once(hass, site, entry, freezer) -> None:
    await start(hass, entry)
    real = site.answer
    site.answer = lambda method, path, data: real(
        method, path, {**data, "password": "changed"} if data and "loginId" in data else data
    )
    for _ in range(12):
        await later(hass, freezer, timedelta(hours=6, minutes=1))
    assert site.sign_ins == 2
    assert len(hass.config_entries.flow.async_progress()) == 1


async def test_outage_keeps_readings(hass, site, entry, freezer) -> None:
    await start(hass, entry)
    site.maintenance = True
    for _ in range(5):
        await later(hass, freezer, timedelta(hours=6, minutes=1))
    assert entry.runtime_data.last_update_success
    assert len(entry.runtime_data.data.readings) == 3
    assert site.sign_ins == 1


async def test_first_setup_during_maintenance_retries(hass, site, entry) -> None:
    site.maintenance = True
    await start(hass, entry)
    assert entry.state is ConfigEntryState.SETUP_RETRY


async def test_changed_site_raises_and_clears_a_repair(hass, site, entry, freezer) -> None:
    await start(hass, entry)
    site.rows = []
    for _ in range(4):
        await later(hass, freezer, timedelta(hours=6, minutes=1))
    issues = ir.async_get(hass)
    assert issues.async_get_issue(DOMAIN, issue_id(entry.entry_id))
    site.rows = [NEWEST]
    await later(hass, freezer, timedelta(hours=6, minutes=1))
    assert issues.async_get_issue(DOMAIN, issue_id(entry.entry_id)) is None


async def test_corrected_date_replaces_the_old_bar(hass, site, entry, freezer) -> None:
    await hass.config.async_set_time_zone("UTC")
    await start(hass, entry)
    site.rows = [("令和8年9月7日 ～ 令和8年11月11日", "25", *NEWEST[2:]), MIDDLE, OLDEST]
    for _ in range(4):
        await later(hass, freezer, timedelta(hours=6, minutes=1))
    assert await bars(hass, entry) == [
        (date(2026, 7, 8), 11),
        (date(2026, 9, 7), 27),
        (date(2026, 11, 11), 25),
    ]


def test_merge_keeps_readings_the_site_dropped() -> None:
    every = parse_readings(Page(rate_page()))
    recent = parse_readings(Page(rate_page(rows=[NEWEST])))
    assert merge(every, recent) == every


async def test_removal_deletes_everything(hass, site, entry, hass_storage) -> None:
    await start(hass, entry)
    await async_wait_recording_done(hass)
    assert f"{DOMAIN}.{entry.entry_id}" in hass_storage
    await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    assert f"{DOMAIN}.{entry.entry_id}" not in hass_storage
    assert await bars(hass, entry) == []


async def test_energy_dashboard_accepts_the_statistics(hass, site, entry) -> None:
    assert await async_setup_component(hass, "energy", {})
    await start(hass, entry)
    await async_wait_recording_done(hass)
    usage, cost = statistic_ids(entry.entry_id)
    manager = await async_get_manager(hass)
    await manager.async_update(
        {
            "energy_sources": [
                {
                    "type": "water",
                    "stat_energy_from": usage,
                    "stat_cost": cost,
                    "entity_energy_price": None,
                    "number_energy_price": None,
                }
            ]
        }
    )
    result = (await async_validate(hass)).as_dict()
    assert result["energy_sources"] == [[]]
