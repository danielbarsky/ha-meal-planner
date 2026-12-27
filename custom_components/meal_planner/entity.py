"""Shared entity base."""

from __future__ import annotations

from homeassistant.helpers.entity import Entity

from .planner import MealPlanner


class MealPlannerEntity(Entity):
    """An entity on the meal planner device."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, planner: MealPlanner, key: str) -> None:
        self._planner = planner
        self._key = key
        self._attr_translation_key = key
        self._attr_unique_id = f"{planner.entry.entry_id}_{key}"
        self._attr_device_info = planner.device_info

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(
            self._planner.async_add_listener(self.async_write_ha_state)
        )
