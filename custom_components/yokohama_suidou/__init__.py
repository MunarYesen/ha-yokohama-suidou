"""Yokohama Waterworks (横浜市水道局) water usage and cost."""

from __future__ import annotations

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import issue_registry as ir

from .const import DOMAIN
from .coordinator import SuidouConfigEntry, SuidouCoordinator, issue_id, readings_store
from .statistics import async_clear

PLATFORMS = [Platform.SENSOR]


async def async_setup_entry(hass: HomeAssistant, entry: SuidouConfigEntry) -> bool:
    """Set up one water account."""
    coordinator = SuidouCoordinator(hass, entry)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: SuidouConfigEntry) -> bool:
    """Unload one water account."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(hass: HomeAssistant, entry: SuidouConfigEntry) -> None:
    """Delete the readings, statistics and repair issue of a removed account."""
    await readings_store(hass, entry.entry_id).async_remove()
    ir.async_delete_issue(hass, DOMAIN, issue_id(entry.entry_id))
    async_clear(hass, entry.entry_id)
