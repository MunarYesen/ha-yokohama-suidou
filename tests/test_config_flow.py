"""Setting up from the user interface."""

import pytest
from homeassistant.data_entry_flow import FlowResultType

from custom_components.yokohama_suidou.const import DOMAIN

from .site import LOGIN, NUMBER, OTHER_NUMBER

pytestmark = pytest.mark.usefixtures("ready")


async def begin(hass):
    return await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})


@pytest.mark.parametrize("advance_notice", [False, True])
async def test_one_account(hass, site, advance_notice: bool) -> None:
    site.advance_notice = advance_notice
    form = await begin(hass)
    result = await hass.config_entries.flow.async_configure(form["flow_id"], LOGIN)
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Yokohama Suidou"
    assert result["data"] == {**LOGIN, "customer_number": NUMBER}


async def test_choose_between_accounts(hass, site) -> None:
    site.numbers = [NUMBER, OTHER_NUMBER]
    form = await begin(hass)
    form = await hass.config_entries.flow.async_configure(form["flow_id"], LOGIN)
    assert form["step_id"] == "account"
    result = await hass.config_entries.flow.async_configure(
        form["flow_id"], {"customer_number": OTHER_NUMBER}
    )
    await hass.async_block_till_done()
    assert result["data"]["customer_number"] == OTHER_NUMBER


async def test_errors_can_be_corrected(hass, site) -> None:
    form = await begin(hass)
    flow_id = form["flow_id"]
    wrong = {**LOGIN, "password": "wrong"}
    form = await hass.config_entries.flow.async_configure(flow_id, wrong)
    assert form["errors"] == {"base": "invalid_auth"}
    site.maintenance = True
    form = await hass.config_entries.flow.async_configure(flow_id, LOGIN)
    assert form["errors"] == {"base": "cannot_connect"}
    site.maintenance = False
    site.numbers = []
    form = await hass.config_entries.flow.async_configure(flow_id, LOGIN)
    assert form["errors"] == {"base": "site_changed"}
    site.numbers = [NUMBER]
    result = await hass.config_entries.flow.async_configure(flow_id, LOGIN)
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_same_account_twice(hass, site, entry) -> None:
    entry.add_to_hass(hass)
    form = await begin(hass)
    result = await hass.config_entries.flow.async_configure(form["flow_id"], LOGIN)
    assert result["reason"] == "already_configured"


async def test_reauth_with_another_account_is_refused(hass, site, entry) -> None:
    entry.add_to_hass(hass)
    site.numbers = [OTHER_NUMBER]
    form = await entry.start_reauth_flow(hass)
    result = await hass.config_entries.flow.async_configure(form["flow_id"], LOGIN)
    assert result["reason"] == "wrong_account"
