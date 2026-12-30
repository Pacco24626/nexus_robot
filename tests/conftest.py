"""Banco di prova con Home Assistant vero (pytest-homeassistant-custom-component)."""

from __future__ import annotations

import pytest

pytest_plugins = ["pytest_homeassistant_custom_component"]


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    yield


@pytest.fixture(autouse=True, scope="session")
def mock_bluetooth_adapters():
    """Il banco di prova finge gli adattatori bluetooth con un nome che la
    habluetooth installata non ha piu': qui il bluetooth non serve."""
    yield


@pytest.fixture
async def finto(socket_enabled):
    """Un robot finto in ascolto su 127.0.0.1, con la porta messa nel protocollo."""
    from custom_components.nexus_robot import protocollo
    from tests.finto_robot import FintoRobot

    robot = FintoRobot()
    porta = await robot.avvia()
    vecchia = protocollo.PORTA
    protocollo.PORTA = porta
    yield robot
    protocollo.PORTA = vecchia
    await robot.ferma()
