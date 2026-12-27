"""Button that generates a meal with the current defaults."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .entity import MealPlannerEntity
from .planner import MealPlannerConfigEntry


async def async_setup_entry(
    hass: HomeAssistant,
    entry: MealPlannerConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the button."""
    async_add_entities([GenerateButton(entry.runtime_data, "generate")])


class GenerateButton(MealPlannerEntity, ButtonEntity):
    """Generate a meal."""

    async def async_press(self) -> None:
        await self._planner.async_generate()
