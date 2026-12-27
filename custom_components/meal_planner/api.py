"""Minimal read-only Google Sheets client using a service account."""

from __future__ import annotations

import asyncio
import json
import re
import time
from typing import Any
from urllib.parse import quote

import aiohttp
import jwt
from yarl import URL

# Fixed on purpose: the key file also names a token URL, but following it would
# let a tampered file send signed requests anywhere.
TOKEN_URL = "https://oauth2.googleapis.com/token"
API_URL = "https://sheets.googleapis.com/v4/spreadsheets"
SCOPE = "https://www.googleapis.com/auth/spreadsheets.readonly"

_TIMEOUT = aiohttp.ClientTimeout(total=30)
_KEY_FIELDS = ("client_email", "private_key", "private_key_id")


class SheetsError(Exception):
    """Reading failed. `code` matches an error key in strings.json."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def parse_key_file(content: str) -> dict[str, str]:
    """Validate a service account key and keep only the fields we need."""
    try:
        data = json.loads(content)
        if data.get("type") != "service_account":
            raise SheetsError("not_service_account")
        key = {name: data[name] for name in _KEY_FIELDS}
        _sign(key)
    except SheetsError:
        raise
    except Exception as err:  # malformed JSON, missing fields or a bad key
        raise SheetsError("invalid_key") from err
    return key


def parse_sheet_id(url: str) -> str:
    """Accept a full Google Sheets link or a bare spreadsheet ID."""
    url = url.strip()
    if match := re.search(r"/spreadsheets/(?:u/\d+/)?d/([\w-]{20,})", url):
        return match[1]
    if re.fullmatch(r"[\w-]{20,}", url):
        return url
    raise SheetsError("invalid_url")


def _sign(credentials: dict[str, str]) -> str:
    now = int(time.time())
    return jwt.encode(
        {
            "iss": credentials["client_email"],
            "scope": SCOPE,
            "aud": TOKEN_URL,
            "iat": now,
            "exp": now + 3600,
        },
        credentials["private_key"],
        algorithm="RS256",
        headers={"kid": credentials["private_key_id"]},
    )


def _error_code(status: int, body: Any) -> str:
    error = body.get("error") if isinstance(body, dict) else None
    error = error if isinstance(error, dict) else {}
    reasons = {
        detail.get("reason")
        for detail in error.get("details", [])
        if isinstance(detail, dict)
    }
    if status == 401:
        return "invalid_auth"
    if status == 403:
        return "api_disabled" if "SERVICE_DISABLED" in reasons else "not_shared"
    if status == 404:
        return "not_found"
    if status == 400 and error.get("status") == "FAILED_PRECONDITION":
        return "not_google_sheet"
    return "cannot_connect"


class SheetsClient:
    """Reads one spreadsheet."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        credentials: dict[str, str],
        spreadsheet_id: str,
    ) -> None:
        self._session = session
        self._credentials = credentials
        self._spreadsheet_id = spreadsheet_id
        self._token = ""
        self._token_expires = 0.0

    async def _async_token(self) -> str:
        if self._token and time.time() < self._token_expires:
            return self._token
        loop = asyncio.get_running_loop()
        try:
            assertion = await loop.run_in_executor(None, _sign, self._credentials)
        except Exception as err:
            raise SheetsError("invalid_auth") from err
        try:
            async with self._session.post(
                TOKEN_URL,
                data={
                    "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
                    "assertion": assertion,
                },
                timeout=_TIMEOUT,
            ) as response:
                if response.status in (400, 401):
                    raise SheetsError("invalid_auth")
                if response.status != 200:
                    raise SheetsError("cannot_connect")
                body = await response.json()
            self._token = body["access_token"]
            self._token_expires = time.time() + body.get("expires_in", 3600) - 60
        except (aiohttp.ClientError, TimeoutError, ValueError, KeyError) as err:
            raise SheetsError("cannot_connect") from err
        return self._token

    async def _async_get(self, path: str, params: dict[str, str]) -> dict[str, Any]:
        token = await self._async_token()
        url = URL(f"{API_URL}/{self._spreadsheet_id}{path}", encoded=True)
        try:
            async with self._session.get(
                url.with_query(params),
                headers={"Authorization": f"Bearer {token}"},
                timeout=_TIMEOUT,
            ) as response:
                if response.status == 200:
                    return await response.json()
                if response.status == 401:
                    self._token = ""
                try:
                    body = await response.json(content_type=None)
                except ValueError:
                    body = None
                raise SheetsError(_error_code(response.status, body))
        except (aiohttp.ClientError, TimeoutError, ValueError) as err:
            raise SheetsError("cannot_connect") from err

    async def async_tabs(self) -> dict[int, str]:
        """Return tab IDs and titles in sheet order."""
        body = await self._async_get("", {"fields": "sheets.properties(sheetId,title)"})
        return {
            tab["properties"].get("sheetId", 0): tab["properties"]["title"]
            for tab in body.get("sheets", [])
        }

    async def async_rows(self, tab_id: int) -> list[list[Any]]:
        """Return every row of a tab, found by ID so renaming it is harmless."""
        tabs = await self.async_tabs()
        if tab_id not in tabs:
            raise SheetsError("tab_missing")
        title = tabs[tab_id].replace("'", "''")
        body = await self._async_get(
            f"/values/{quote(f"'{title}'", safe='')}",
            {"valueRenderOption": "UNFORMATTED_VALUE"},
        )
        return body.get("values", [])
