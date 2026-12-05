import os
import shutil
import socket

import subprocess  # nosec B404
import time
from pathlib import Path
from uuid import uuid4

import pytest
import requests

from ru.hse.client.Client import Client


def _wait_for_server(process: subprocess.Popen, base_url: str) -> None:
    deadline = time.monotonic() + 15
    last_status = "starting"
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError(f"Java server exited with status {process.returncode}")
        try:
            # Сервер регистрирует этот маршрут последним.
            response = requests.post(
                f"{base_url}/account/balance",
                json={"login": "fixture_readiness", "session": 0},
                timeout=0.5,
            )
        except (requests.ConnectionError, requests.Timeout) as error:
            last_status = str(error)
        else:
            if response.status_code == 200:
                return
            last_status = f"HTTP {response.status_code}"
        time.sleep(0.1)
    raise RuntimeError(f"Java server at {base_url} did not become ready: {last_status}")


@pytest.fixture(scope="module")
def server_url(tmp_path_factory):
    external_url = os.getenv("SERVER_URL")
    if external_url:
        yield external_url
        return

    java = shutil.which("java")
    if java is None:
        raise RuntimeError("Java 17 or later is required for system tests")
    jar_path = Path(__file__).resolve().parents[4] / "server" / "HomeTask04Java.jar"
    host = "127.0.0.1"
    with socket.socket() as sock:
        sock.bind((host, 0))
        port = sock.getsockname()[1]

    with subprocess.Popen(  # nosec B603
        [str(Path(java).resolve()), "-jar", str(jar_path), str(port)],
        cwd=tmp_path_factory.mktemp("account-server"),
        stdin=subprocess.PIPE,
        text=True,
    ) as process:
        try:
            base_url = f"http://{host}:{port}"
            _wait_for_server(process, base_url)
            yield base_url
        finally:
            try:
                process.communicate(input="stop\n", timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.communicate()


class TestServerClientSystem:
    def test_client_register_success(self, server_url, sample_password):
        client = Client(server_url, None)
        login = f"register_{uuid4().hex}"

        account = client.register(login, sample_password)

        assert account is not None
        assert isinstance(account.active_session, int)
        assert account.active_session >= 0
        assert client.logout(account)

    def test_client_login_success(self, server_url, sample_password):
        client = Client(server_url, None)
        login = f"relogin_{uuid4().hex}"
        account = client.register(login, sample_password)
        client.logout(account)

        account = client.login(login, sample_password)

        assert account is not None
        assert isinstance(account.active_session, int)
        assert account.active_session >= 0
        assert client.logout(account)
