"""Shared fixtures."""

import pytest
from homeassistant.components.recorder import Recorder, migration
from homeassistant.helpers import recorder as recorder_helper
from pytest_homeassistant_custom_component.common import MockConfigEntry
from sqlalchemy.orm import Session

from custom_components.yokohama_suidou.const import DOMAIN

from .site import LOGIN, LOGIN_PAGE, MEMBER_PAGE, NOTICE_PAGE, NUMBER, FakeSite

# The recorder test fixture inspects annotations in these modules that use names Home Assistant
# only imports for type checking. Python 3.14 then fails to resolve them.
for _module in (migration, recorder_helper):
    for _name, _value in {"Recorder": Recorder, "Session": Session}.items():
        if not hasattr(_module, _name):
            setattr(_module, _name, _value)


@pytest.fixture
def ready(recorder_mock, enable_custom_integrations) -> None:
    """Start the recorder first, then allow this integration to load."""


@pytest.fixture
def site(aioclient_mock) -> FakeSite:
    """Serve the fake member site to Home Assistant."""
    fake = FakeSite()
    aioclient_mock.get(LOGIN_PAGE, side_effect=fake.mock)
    aioclient_mock.post(MEMBER_PAGE, side_effect=fake.mock)
    aioclient_mock.post(NOTICE_PAGE, side_effect=fake.mock)
    return fake


@pytest.fixture
def entry() -> MockConfigEntry:
    """Return a configured account that is not set up yet."""
    return MockConfigEntry(
        domain=DOMAIN,
        title="Yokohama Suidou",
        unique_id=NUMBER,
        data={**LOGIN, "customer_number": NUMBER},
    )
