from secrets import token_hex

import pytest


@pytest.fixture
def sample_password() -> str:
    return token_hex(16)
