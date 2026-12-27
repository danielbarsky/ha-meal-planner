"""Sensor holding the latest generated meal."""

from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import SensorEntity
from homeassistant.const import MAX_LENGTH_STATE_STATE
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .entity import MealPlannerEntity
from .planner import MealPlannerConfigEntry


async def async_setup_entry(
    hass: HomeAssistant,
    entry: MealPlannerConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the sensor."""
    async_add_entities([MealSensor(entry.runtime_data, "meal")])


class MealSensor(MealPlannerEntity, SensorEntity):
    """The latest meal; who eats what is in the attributes."""

    @property
    def native_value(self) -> str | None:
        if (meal := self._planner.last_meal) is None:
            return None
        return meal["meal"][:MAX_LENGTH_STATE_STATE]

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        if (meal := self._planner.last_meal) is None:
            return None
        return {key: value for key, value in meal.items() if key != "meal"}
