"""Config flow: sign in, then choose the account if the login has several."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_PASSWORD
from homeassistant.helpers.aiohttp_client import async_create_clientsession
from homeassistant.helpers.selector import (
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .client import LoginRejected, SiteUnavailable, SuidouClient
from .const import CONF_CUSTOMER_NUMBER, CONF_LOGIN_ID, CONF_LOGIN_REJECTED, DOMAIN
from .parser import SiteChanged

_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_LOGIN_ID): TextSelector(),
        vol.Required(CONF_PASSWORD): TextSelector(
            TextSelectorConfig(type=TextSelectorType.PASSWORD)
        ),
    }
)


class SuidouConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle setup and signing in again."""

    VERSION = 1

    def __init__(self) -> None:
        self._login: dict[str, str] = {}
        self._numbers: list[str] = []

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Ask for the member site login."""
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = await self._async_sign_in(user_input)
            if not errors:
                if len(self._numbers) == 1:
                    return await self._async_create(self._numbers[0])
                return await self.async_step_account()
        return self._show_login("user", errors)

    async def async_step_account(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Choose which customer number to add."""
        if user_input is not None:
            return await self._async_create(user_input[CONF_CUSTOMER_NUMBER])
        return self.async_show_form(
            step_id="account",
            data_schema=vol.Schema({vol.Required(CONF_CUSTOMER_NUMBER): vol.In(self._numbers)}),
        )

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        """Start again after the site refused the stored login."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for the login again, keeping the collected history."""
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = await self._async_sign_in(user_input)
            if not errors:
                entry = self._get_reauth_entry()
                if entry.data[CONF_CUSTOMER_NUMBER] not in self._numbers:
                    return self.async_abort(reason="wrong_account")
                return self.async_update_reload_and_abort(
                    entry, data_updates={**self._login, CONF_LOGIN_REJECTED: False}
                )
        return self._show_login("reauth_confirm", errors)

    def _show_login(self, step_id: str, errors: dict[str, str]) -> ConfigFlowResult:
        return self.async_show_form(step_id=step_id, data_schema=_SCHEMA, errors=errors)

    async def _async_sign_in(self, user_input: dict[str, Any]) -> dict[str, str]:
        """Try the login once and remember the customer numbers it can see."""
        client = SuidouClient(
            async_create_clientsession(self.hass),
            user_input[CONF_LOGIN_ID],
            user_input[CONF_PASSWORD],
        )
        try:
            page = await client.async_sign_in()
        except LoginRejected:
            return {"base": "invalid_auth"}
        except SiteUnavailable:
            return {"base": "cannot_connect"}
        except SiteChanged:
            return {"base": "site_changed"}
        self._login = dict(user_input)
        self._numbers = page.customer_numbers
        return {}

    async def _async_create(self, customer_number: str) -> ConfigFlowResult:
        await self.async_set_unique_id(customer_number)
        self._abort_if_unique_id_configured()
        return self.async_create_entry(
            title="Yokohama Suidou",
            data={**self._login, CONF_CUSTOMER_NUMBER: customer_number},
        )
