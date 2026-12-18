"""Sensors for the latest meter reading."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
)
from homeassistant.const import EntityCategory, UnitOfVolume
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import SuidouConfigEntry, SuidouCoordinator, SuidouData


@dataclass(frozen=True, kw_only=True)
class SuidouSensorDescription(SensorEntityDescription):
    """A sensor and how to read its value."""

    value: Callable[[SuidouData], int | float | date | datetime]


# No state class: these repeat the last reading until the next one, so they must not become
# long-term statistics. The Energy Dashboard uses the statistics from `statistics.py`.
SENSORS = (
    SuidouSensorDescription(
        key="latest_usage",
        translation_key="latest_usage",
        device_class=SensorDeviceClass.WATER,
        native_unit_of_measurement=UnitOfVolume.CUBIC_METERS,
        value=lambda data: data.readings[-1].usage_m3,
    ),
    SuidouSensorDescription(
        key="latest_bill",
        translation_key="latest_bill",
        device_class=SensorDeviceClass.MONETARY,
        native_unit_of_measurement="JPY",
        suggested_display_precision=0,
        value=lambda data: data.readings[-1].total_yen,
    ),
    SuidouSensorDescription(
        key="daily_average",
        translation_key="daily_average",
        native_unit_of_measurement="L/d",
        suggested_display_precision=0,
        value=lambda data: round(data.readings[-1].litres_per_day, 1),
    ),
    SuidouSensorDescription(
        key="last_reading",
        translation_key="last_reading",
        device_class=SensorDeviceClass.DATE,
        value=lambda data: data.readings[-1].end,
    ),
    SuidouSensorDescription(
        key="last_checked",
        translation_key="last_checked",
        device_class=SensorDeviceClass.TIMESTAMP,
        entity_category=EntityCategory.DIAGNOSTIC,
        value=lambda data: data.checked_at,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SuidouConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the sensors of one water account."""
    async_add_entities(SuidouSensor(entry, description) for description in SENSORS)


class SuidouSensor(CoordinatorEntity[SuidouCoordinator], SensorEntity):
    """One value from the latest meter reading."""

    _attr_has_entity_name = True
    entity_description: SuidouSensorDescription

    def __init__(self, entry: SuidouConfigEntry, description: SuidouSensorDescription) -> None:
        super().__init__(entry.runtime_data)
        self.entity_description = description
        self._attr_unique_id = f"{entry.entry_id}_{description.key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name="Yokohama Suidou",
            manufacturer="横浜市水道局",
            entry_type=DeviceEntryType.SERVICE,
        )

    @property
    def native_value(self) -> int | float | date | datetime:
        """Return the value from the latest reading."""
        return self.entity_description.value(self.coordinator.data)
