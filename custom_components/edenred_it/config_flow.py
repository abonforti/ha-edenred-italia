"""Config flow for Edenred Italia."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.core import HomeAssistant
from homeassistant.helpers.selector import (
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .api import EdenredAuthError, EdenredClient, EdenredError, new_session
from .const import CONF_REFRESH_TOKEN, DOMAIN, PORTAL_URL, TOKEN_SNIPPET

_LOGGER = logging.getLogger(__name__)

STEP_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_REFRESH_TOKEN): TextSelector(
            TextSelectorConfig(type=TextSelectorType.PASSWORD)
        )
    }
)


async def _validate(hass: HomeAssistant, token: str) -> tuple[str, str]:
    """Run refresh + portal + session object; return (rotated token, beneficiary id)."""
    session = new_session(hass)
    try:
        client = EdenredClient(session, token)
        new_token = await client.refresh()
        await client.open_portal()
        account = await client.session_object()
    finally:
        session.detach()
    return new_token, account.beneficiary_id


class EdenredConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Edenred Italia."""

    VERSION = 1

    async def _async_handle_token(
        self, step_id: str, user_input: dict[str, Any] | None, reauth: bool
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            try:
                new_token, beneficiary_id = await _validate(
                    self.hass, user_input[CONF_REFRESH_TOKEN].strip()
                )
            except EdenredAuthError:
                _LOGGER.warning("Token rejected by Edenred")
                errors["base"] = "invalid_auth"
            except EdenredError as err:
                # Error texts carry only HTTP status codes and URL paths.
                _LOGGER.warning("Validation failed: %s", err)
                errors["base"] = "cannot_connect"
            except Exception:
                _LOGGER.exception("Unexpected error during validation")
                errors["base"] = "unknown"
            else:
                await self.async_set_unique_id(beneficiary_id)
                if reauth:
                    self._abort_if_unique_id_mismatch(reason="wrong_account")
                    return self.async_update_reload_and_abort(
                        self._get_reauth_entry(),
                        data_updates={CONF_REFRESH_TOKEN: new_token},
                    )
                self._abort_if_unique_id_configured()
                return self.async_create_entry(
                    title="Edenred Ticket Restaurant",
                    data={CONF_REFRESH_TOKEN: new_token},
                )
        return self.async_show_form(
            step_id=step_id,
            data_schema=STEP_SCHEMA,
            errors=errors,
            description_placeholders={"portal_url": PORTAL_URL, "snippet": TOKEN_SNIPPET},
        )

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Handle the initial step."""
        return await self._async_handle_token("user", user_input, reauth=False)

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        """Start the re-authentication flow."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for a new refresh token."""
        return await self._async_handle_token("reauth_confirm", user_input, reauth=True)
