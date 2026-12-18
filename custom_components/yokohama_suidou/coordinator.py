"""Check the member site once a day and keep every reading seen."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_PASSWORD
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.aiohttp_client import async_create_clientsession
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .client import LoginRejected, SiteUnavailable, SuidouClient
from .const import (
    CHECK_INTERVAL,
    CONF_CUSTOMER_NUMBER,
    CONF_LOGIN_ID,
    CONF_LOGIN_REJECTED,
    DOMAIN,
    POLL_INTERVAL,
    RETRY_INTERVAL,
)
from .parser import Reading, SiteChanged
from .statistics import async_publish

_LOGGER = logging.getLogger(__name__)

type SuidouConfigEntry = ConfigEntry[SuidouCoordinator]


def readings_store(hass: HomeAssistant, entry_id: str) -> Store[dict[str, Any]]:
    """Return the private store holding one entry's readings."""
    return Store(hass, 1, f"{DOMAIN}.{entry_id}", private=True, atomic_writes=True)


def issue_id(entry_id: str) -> str:
    """Return the repair issue ID used when the site no longer reads as expected."""
    return f"site_changed_{entry_id}"


@dataclass(frozen=True, slots=True)
class SuidouData:
    """Every reading known, oldest first, and when the site was last read."""

    readings: list[Reading]
    checked_at: datetime


class SuidouCoordinator(DataUpdateCoordinator[SuidouData]):
    """Fetch readings sparingly and publish them as statistics."""

    config_entry: SuidouConfigEntry

    def __init__(self, hass: HomeAssistant, entry: SuidouConfigEntry) -> None:
        super().__init__(
            hass, _LOGGER, config_entry=entry, name=DOMAIN, update_interval=POLL_INTERVAL
        )
        self._store = readings_store(hass, entry.entry_id)
        self._client = SuidouClient(
            async_create_clientsession(hass), entry.data[CONF_LOGIN_ID], entry.data[CONF_PASSWORD]
        )
        self._known: SuidouData | None = None
        self._attempted_at: datetime | None = None

    async def _async_setup(self) -> None:
        """Load what earlier runs stored, so a restart needs no sign-in."""
        stored = await self._store.async_load()
        if not stored:
            return
        self._attempted_at = _timestamp(stored["attempted_at"])
        checked_at = _timestamp(stored["checked_at"])
        if checked_at is not None:
            self._known = SuidouData(
                [Reading.from_dict(item) for item in stored["readings"]], checked_at
            )
            async_publish(self.hass, self.config_entry.entry_id, self._known.readings)

    async def _async_update_data(self) -> SuidouData:
        entry = self.config_entry
        if entry.data.get(CONF_LOGIN_REJECTED):
            raise ConfigEntryAuthFailed(translation_domain=DOMAIN, translation_key="login_rejected")
        now = dt_util.utcnow()
        if self._known is not None and now - self._known.checked_at < CHECK_INTERVAL:
            return self._known
        if self._attempted_at is not None and now - self._attempted_at < RETRY_INTERVAL:
            return self._known_or_fail("waiting before trying again")

        self._attempted_at = now
        await self._async_save()
        try:
            fetched = await self._client.async_readings(entry.data[CONF_CUSTOMER_NUMBER])
        except LoginRejected as err:
            # Signing in again should check straight away, not wait out the retry gap.
            self._attempted_at = None
            await self._async_save()
            self.hass.config_entries.async_update_entry(
                entry, data={**entry.data, CONF_LOGIN_REJECTED: True}
            )
            raise ConfigEntryAuthFailed(
                translation_domain=DOMAIN, translation_key="login_rejected"
            ) from err
        except SiteUnavailable as err:
            return self._known_or_fail(str(err))
        except SiteChanged as err:
            ir.async_create_issue(
                self.hass,
                DOMAIN,
                issue_id(entry.entry_id),
                is_fixable=False,
                severity=ir.IssueSeverity.WARNING,
                translation_key="site_changed",
                translation_placeholders={"reason": str(err)},
            )
            return self._known_or_fail(str(err))

        ir.async_delete_issue(self.hass, DOMAIN, issue_id(entry.entry_id))
        previous = self._known.readings if self._known else []
        readings = merge(previous, fetched)
        self._known = SuidouData(readings, now)
        await self._async_save()
        dates = {item.end for item in readings}
        async_publish(
            self.hass,
            entry.entry_id,
            readings,
            rebuild=any(item.end not in dates for item in previous),
        )
        return self._known

    def _known_or_fail(self, reason: str) -> SuidouData:
        """Keep showing stored readings through an outage; they only change every two months."""
        if self._known is None:
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="unavailable",
                translation_placeholders={"reason": reason},
            )
        _LOGGER.debug("Keeping stored readings: %s", reason)
        return self._known

    async def _async_save(self) -> None:
        known = self._known
        await self._store.async_save(
            {
                "attempted_at": self._attempted_at.isoformat() if self._attempted_at else None,
                "checked_at": known.checked_at.isoformat() if known else None,
                "readings": [item.as_dict() for item in known.readings] if known else [],
            }
        )


def merge(stored: list[Reading], fetched: list[Reading]) -> list[Reading]:
    """Combine stored readings with the site's list.

    The site only goes back two years, so older stored readings are kept. From the oldest
    reading it lists onwards, the site is right: that is how corrections replace old values.
    """
    return [item for item in stored if item.end < fetched[0].end] + fetched


def _timestamp(value: str | None) -> datetime | None:
    return dt_util.parse_datetime(value) if value else None
