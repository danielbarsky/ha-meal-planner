"""Setup, reconfigure and reauth for Meal Planner."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from homeassistant.components.file_upload import process_uploaded_file
from homeassistant.config_entries import (
    SOURCE_REAUTH,
    SOURCE_RECONFIGURE,
    SOURCE_USER,
    ConfigFlow,
    ConfigFlowResult,
)
from homeassistant.helpers import selector
from homeassistant.helpers.aiohttp_client import async_get_clientsession
import voluptuous as vol

from .api import SheetsClient, SheetsError, parse_key_file, parse_sheet_id
from .const import (
    CONF_CREDENTIALS,
    CONF_KEY_FILE,
    CONF_SHEET_URL,
    CONF_SPREADSHEET_ID,
    CONF_TAB_ID,
    DOMAIN,
)
from .engine import SheetFormatError, parse_menu

_URL_ERRORS = {"invalid_url", "not_shared", "not_found", "not_google_sheet"}
_KEY_ERRORS = {"invalid_key", "not_service_account", "upload_expired", "invalid_auth"}


class MealPlannerConfigFlow(ConfigFlow, domain=DOMAIN):
    """Ask for the sheet and the key, then which tab to read."""

    VERSION = 1

    def __init__(self) -> None:
        self._url = ""
        self._credentials: dict[str, str] | None = None
        self._key_file_id: str | None = None
        self._key_error: str | None = None
        self._spreadsheet_id = ""
        self._tabs: dict[int, str] = {}
        self._client: SheetsClient | None = None

    def _read_key(self, file_id: str) -> dict[str, str]:
        try:
            with process_uploaded_file(self.hass, file_id) as path:
                content = path.read_bytes()
        except (OSError, ValueError) as err:
            raise SheetsError("upload_expired") from err
        try:
            # utf-8-sig: some editors add a byte order mark when saving.
            return parse_key_file(content.decode("utf-8-sig"))
        except UnicodeDecodeError as err:
            raise SheetsError("invalid_key") from err

    async def _async_accept_key(self, file_id: str) -> None:
        """Read an upload once and remember the outcome.

        Home Assistant deletes the file after it is read, but its form sends
        the same file ID again when the user retries after an error.
        """
        if file_id != self._key_file_id:
            self._key_file_id = file_id
            self._key_error = None
            try:
                self._credentials = await self.hass.async_add_executor_job(
                    self._read_key, file_id
                )
            except SheetsError as err:
                self._key_error = err.code
        if self._key_error:
            raise SheetsError(self._key_error)

    async def _async_connect(self, user_input: dict[str, Any]) -> None:
        self._url = user_input[CONF_SHEET_URL]
        if file_id := user_input.get(CONF_KEY_FILE):
            await self._async_accept_key(file_id)
        if self._credentials is None:
            raise SheetsError("key_required")
        self._spreadsheet_id = parse_sheet_id(self._url)
        self._client = SheetsClient(
            async_get_clientsession(self.hass), self._credentials, self._spreadsheet_id
        )
        self._tabs = await self._client.async_tabs()

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for the sheet link and the service account key."""
        errors: dict[str, str] = {}
        if user_input is not None:
            try:
                await self._async_connect(user_input)
            except SheetsError as err:
                field = (
                    CONF_SHEET_URL
                    if err.code in _URL_ERRORS
                    else CONF_KEY_FILE
                    if err.code in _KEY_ERRORS | {"key_required"}
                    else "base"
                )
                errors[field] = err.code
            else:
                return await self.async_step_tab()

        # An accepted key is remembered, so a typo in the link does not force
        # a second upload. When reconfiguring, the current key is kept.
        key_field = vol.Required if self._credentials is None else vol.Optional
        email = (self._credentials or {}).get("client_email", "the service account")
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Required(
                        CONF_SHEET_URL, default=self._url or vol.UNDEFINED
                    ): selector.TextSelector(
                        selector.TextSelectorConfig(type=selector.TextSelectorType.URL)
                    ),
                    key_field(CONF_KEY_FILE): selector.FileSelector(
                        selector.FileSelectorConfig(accept=".json,application/json")
                    ),
                }
            ),
            errors=errors,
            description_placeholders={"email": email},
        )

    async def async_step_tab(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask which tab holds the dishes and check it can be read."""
        errors: dict[str, str] = {}
        if user_input is not None:
            tab_id = int(user_input[CONF_TAB_ID])
            assert self._client is not None
            try:
                parse_menu(await self._client.async_rows(tab_id))
            except (SheetsError, SheetFormatError) as err:
                errors["base"] = err.code
            else:
                return await self._async_finish(tab_id)

        default = str(next(iter(self._tabs)))
        if self.source != SOURCE_USER:
            current = self._existing_entry().data[CONF_TAB_ID]
            default = str(current) if current in self._tabs else default
        return self.async_show_form(
            step_id="tab",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_TAB_ID, default=default): selector.SelectSelector(
                        selector.SelectSelectorConfig(
                            options=[
                                selector.SelectOptionDict(value=str(key), label=title)
                                for key, title in self._tabs.items()
                            ],
                            mode=selector.SelectSelectorMode.DROPDOWN,
                        )
                    )
                }
            ),
            errors=errors,
        )

    def _existing_entry(self):
        if self.source == SOURCE_REAUTH:
            return self._get_reauth_entry()
        return self._get_reconfigure_entry()

    async def _async_finish(self, tab_id: int) -> ConfigFlowResult:
        data = {
            CONF_SPREADSHEET_ID: self._spreadsheet_id,
            CONF_TAB_ID: tab_id,
            CONF_CREDENTIALS: self._credentials,
        }
        unique_id = f"{self._spreadsheet_id}_{tab_id}"
        if self.source in (SOURCE_REAUTH, SOURCE_RECONFIGURE):
            entry = self._existing_entry()
            other = self.hass.config_entries.async_entry_for_domain_unique_id(
                DOMAIN, unique_id
            )
            if other is not None and other.entry_id != entry.entry_id:
                return self.async_abort(reason="already_configured")
            return self.async_update_reload_and_abort(
                entry, unique_id=unique_id, data=data
            )
        await self.async_set_unique_id(unique_id)
        self._abort_if_unique_id_configured()
        return self.async_create_entry(title="Meal planner", data=data)

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Change the sheet, the tab or the key."""
        data = self._get_reconfigure_entry().data
        self._credentials = dict(data[CONF_CREDENTIALS])
        self._url = self._link(data[CONF_SPREADSHEET_ID])
        return await self.async_step_user()

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        """Google rejected the key, so ask for a new one."""
        self._url = self._link(entry_data[CONF_SPREADSHEET_ID])
        return await self.async_step_user()

    @staticmethod
    def _link(spreadsheet_id: str) -> str:
        return f"https://docs.google.com/spreadsheets/d/{spreadsheet_id}/edit"
