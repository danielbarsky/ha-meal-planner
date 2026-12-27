"""Ties the sheet, the saved settings and the engine together."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from dataclasses import asdict, replace
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .api import SheetsClient, SheetsError
from .const import (
    CONF_CREDENTIALS,
    CONF_SPREADSHEET_ID,
    CONF_TAB_ID,
    DOMAIN,
    HISTORY_MEALS,
    STORAGE_VERSION,
)
from .engine import (
    DIFFICULTIES,
    TASTES,
    TIMES,
    Constraints,
    Menu,
    NoMealError,
    SheetFormatError,
    generate_meal,
    parse_menu,
)

_LOGGER = logging.getLogger(__name__)

type MealPlannerConfigEntry = ConfigEntry[MealPlanner]

_CHOICES = {"taste": TASTES, "max_time": TIMES, "max_difficulty": DIFFICULTIES}

_BLOCKER_LABELS = {
    "taste": "sweet or savory",
    "protein_for_everyone": "protein for everyone",
    "vegetable_for_everyone": "vegetable for everyone",
    "max_time": "maximum preparation time",
    "max_difficulty": "maximum difficulty",
}


def get_store(hass: HomeAssistant, entry_id: str) -> Store[dict[str, Any]]:
    """Private store: it holds a copy of the family's dish list."""
    return Store(hass, STORAGE_VERSION, f"{DOMAIN}.{entry_id}", private=True)


class MealPlanner:
    """Runtime state of one config entry."""

    def __init__(self, hass: HomeAssistant, entry: MealPlannerConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        self.settings = Constraints()
        self.last_meal: dict[str, Any] | None = None
        self.device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=entry.title,
            entry_type=DeviceEntryType.SERVICE,
        )
        self._client = SheetsClient(
            async_get_clientsession(hass),
            entry.data[CONF_CREDENTIALS],
            entry.data[CONF_SPREADSHEET_ID],
        )
        self._store = get_store(hass, entry.entry_id)
        self._rows: list[list[Any]] | None = None
        self._history: list[list[str]] = []
        self._listeners: set[Callable[[], None]] = set()
        self._lock = asyncio.Lock()

    async def async_load(self) -> None:
        """Restore settings, history and the last good copy of the sheet."""
        data = await self._store.async_load() or {}
        saved = {
            name: value
            for name, value in data.get("settings", {}).items()
            if (
                value in _CHOICES[name]
                if name in _CHOICES
                else hasattr(self.settings, name)
            )
        }
        self.settings = replace(self.settings, **saved)
        self._history = data.get("history", [])
        self.last_meal = data.get("last_meal")
        source = [self.entry.data[CONF_SPREADSHEET_ID], self.entry.data[CONF_TAB_ID]]
        if data.get("source") == source:
            self._rows = data.get("rows")

    async def _async_save(self) -> None:
        await self._store.async_save(
            {
                "settings": asdict(self.settings),
                "history": self._history,
                "last_meal": self.last_meal,
                "source": [
                    self.entry.data[CONF_SPREADSHEET_ID],
                    self.entry.data[CONF_TAB_ID],
                ],
                "rows": self._rows,
            }
        )

    @callback
    def async_add_listener(self, listener: Callable[[], None]) -> Callable[[], None]:
        """Call `listener` whenever settings or the meal change."""
        self._listeners.add(listener)
        return lambda: self._listeners.discard(listener)

    @callback
    def _notify(self) -> None:
        for listener in list(self._listeners):
            listener()

    async def async_set(self, name: str, value: Any) -> None:
        """Change a default setting."""
        self.settings = replace(self.settings, **{name: value})
        self._notify()
        await self._async_save()

    async def _async_menu(self) -> tuple[Menu, bool]:
        """Read the sheet, falling back to the last good copy."""
        try:
            rows = await self._client.async_rows(self.entry.data[CONF_TAB_ID])
            menu = parse_menu(rows)
        except (SheetsError, SheetFormatError) as err:
            if err.code == "invalid_auth":
                self.entry.async_start_reauth(self.hass)
            if self._rows is None:
                raise HomeAssistantError(
                    translation_domain=DOMAIN, translation_key=err.code
                ) from err
            _LOGGER.warning(
                "Could not read the sheet (%s), using the last good copy", err.code
            )
            return parse_menu(self._rows), True
        self._rows = rows
        return menu, False

    async def async_generate(
        self, overrides: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        """Generate a meal. Overrides apply to this run only."""
        async with self._lock:
            menu, from_cache = await self._async_menu()
            constraints = replace(self.settings, **(overrides or {}))
            recent = {name for meal in self._history for name in meal}
            try:
                meal = await self.hass.async_add_executor_job(
                    generate_meal, menu, constraints, recent
                )
            except NoMealError as err:
                if not err.blockers:
                    raise ServiceValidationError(
                        translation_domain=DOMAIN, translation_key="no_meal"
                    ) from err
                raise ServiceValidationError(
                    translation_domain=DOMAIN,
                    translation_key="no_meal_blocked",
                    translation_placeholders={
                        "blockers": ", ".join(
                            _BLOCKER_LABELS[name] for name in err.blockers
                        )
                    },
                ) from err

            self._history = [*self._history, meal.names][-HISTORY_MEALS:]
            self.last_meal = {
                **meal.as_dict(),
                "constraints": asdict(constraints),
                "generated_at": dt_util.now().isoformat(),
                "from_cached_sheet": from_cache,
            }
            self._notify()
            await self._async_save()
            return self.last_meal
