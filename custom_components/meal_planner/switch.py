"""Switches for the default constraints."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .entity import MealPlannerEntity
from .planner import MealPlannerConfigEntry


async def async_setup_entry(
    hass: HomeAssistant,
    entry: MealPlannerConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the switches."""
    async_add_entities(
        ConstraintSwitch(entry.runtime_data, key)
        for key in ("protein_for_everyone", "vegetable_for_everyone")
    )


class ConstraintSwitch(MealPlannerEntity, SwitchEntity):
    """One on/off constraint."""

    _attr_entity_category = EntityCategory.CONFIG

    @property
    def is_on(self) -> bool:
        return getattr(self._planner.settings, self._key)

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._planner.async_set(self._key, True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._planner.async_set(self._key, False)
