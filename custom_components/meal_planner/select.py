"""Dropdowns for the default constraints."""

from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .engine import DIFFICULTIES, TASTES, TIMES
from .entity import MealPlannerEntity
from .planner import MealPlanner, MealPlannerConfigEntry


async def async_setup_entry(
    hass: HomeAssistant,
    entry: MealPlannerConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the dropdowns."""
    async_add_entities(
        ConstraintSelect(entry.runtime_data, key, options)
        for key, options in (
            ("taste", TASTES),
            ("max_time", TIMES),
            ("max_difficulty", DIFFICULTIES),
        )
    )


class ConstraintSelect(MealPlannerEntity, SelectEntity):
    """One constraint with a fixed set of choices."""

    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, planner: MealPlanner, key: str, options: list[str]) -> None:
        super().__init__(planner, key)
        self._attr_options = options

    @property
    def current_option(self) -> str:
        return getattr(self._planner.settings, self._key)

    async def async_select_option(self, option: str) -> None:
        await self._planner.async_set(self._key, option)
