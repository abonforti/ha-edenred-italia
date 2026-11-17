"""Sensors for Edenred Italia."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import CURRENCY_EURO
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import EdenredConfigEntry
from .api import Movement
from .const import DOMAIN
from .coordinator import EdenredCoordinator, EdenredData


def _money(value: Decimal | None) -> float | None:
    return None if value is None else round(float(value), 2)


def _movement_attrs(move: Movement | None, with_shop: bool) -> dict[str, Any]:
    if move is None:
        return {}
    attrs: dict[str, Any] = {"amount": _money(move.amount), "vouchers": move.vouchers}
    if with_shop:
        attrs["shop"] = move.shop
    return attrs


@dataclass(frozen=True, kw_only=True)
class EdenredSensorDescription(SensorEntityDescription):
    """Describes an Edenred sensor."""

    value_fn: Callable[[EdenredData], float | int | datetime | None]
    attrs_fn: Callable[[EdenredData], dict[str, Any]] | None = None


SENSORS: tuple[EdenredSensorDescription, ...] = (
    EdenredSensorDescription(
        key="balance",
        translation_key="balance",
        device_class=SensorDeviceClass.MONETARY,
        state_class=SensorStateClass.TOTAL,
        native_unit_of_measurement=CURRENCY_EURO,
        value_fn=lambda d: _money(d.balance_total),
        attrs_fn=lambda d: {
            "effective": _money(d.balance_effective),
            "pending": _money(d.balance_pending),
        },
    ),
    EdenredSensorDescription(
        key="vouchers",
        translation_key="vouchers",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda d: d.vouchers_count,
    ),
    EdenredSensorDescription(
        key="last_redemption",
        translation_key="last_redemption",
        device_class=SensorDeviceClass.TIMESTAMP,
        value_fn=lambda d: d.last_redemption.when if d.last_redemption else None,
        attrs_fn=lambda d: _movement_attrs(d.last_redemption, True),
    ),
    EdenredSensorDescription(
        key="last_issuance",
        translation_key="last_issuance",
        device_class=SensorDeviceClass.TIMESTAMP,
        value_fn=lambda d: d.last_issuance.when if d.last_issuance else None,
        attrs_fn=lambda d: _movement_attrs(d.last_issuance, False),
    ),
    EdenredSensorDescription(
        key="spent_this_month",
        translation_key="spent_this_month",
        device_class=SensorDeviceClass.MONETARY,
        native_unit_of_measurement=CURRENCY_EURO,
        value_fn=lambda d: _money(d.spent_this_month),
    ),
    EdenredSensorDescription(
        key="issued_this_month",
        translation_key="issued_this_month",
        device_class=SensorDeviceClass.MONETARY,
        native_unit_of_measurement=CURRENCY_EURO,
        value_fn=lambda d: _money(d.issued_this_month),
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: EdenredConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the sensors."""
    coordinator = entry.runtime_data
    async_add_entities(EdenredSensor(coordinator, entry, desc) for desc in SENSORS)


class EdenredSensor(CoordinatorEntity[EdenredCoordinator], SensorEntity):
    """An Edenred sensor."""

    _attr_has_entity_name = True
    entity_description: EdenredSensorDescription

    def __init__(
        self,
        coordinator: EdenredCoordinator,
        entry: EdenredConfigEntry,
        description: EdenredSensorDescription,
    ) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator)
        self.entity_description = description
        self._attr_unique_id = f"{entry.unique_id}_{description.key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, str(entry.unique_id))},
            name="Edenred Ticket Restaurant",
            manufacturer="Edenred",
        )

    @property
    def native_value(self) -> float | int | datetime | None:
        """Return the value."""
        return self.entity_description.value_fn(self.coordinator.data)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Return extra attributes."""
        if self.entity_description.attrs_fn is None:
            return None
        return self.entity_description.attrs_fn(self.coordinator.data)
