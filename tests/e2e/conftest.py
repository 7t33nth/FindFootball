import pytest

from app.db.session import Sessions
from tests.conftest import FakeClock
from tests.e2e.world import World


@pytest.fixture
def world(sessions: Sessions, clock: FakeClock) -> World:
    return World(sessions, clock)
