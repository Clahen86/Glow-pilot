"""Shared test setup for Glow Pilot."""

import pytest


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    yield


@pytest.fixture(autouse=True)
async def utc(hass):
    await hass.config.async_set_time_zone("UTC")
