import io
from contextlib import asynccontextmanager
import logging
from time import time

import httpx
import pytest
from pydantic import SecretStr, ValidationError

from app.core.config import Settings
from app.core.logging import JsonFormatter
from app.core.security import COOKIE, Credentials
from app.main import create_app
from conftest import AUTH, TOKEN

pytestmark = pytest.mark.anyio
PROTECTED = ["/api/v1/system/status", "/api/v1/tools", "/api/v1/runs"]


@asynccontextmanager
async def client_for(app, base_url="http://api.test", **options):
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=base_url, **options) as client:
            yield client


def app_for(**config):
    return create_app(Settings(_env_file=None, model="test", **config))


async def test_routes_need_the_token_except_health_and_docs(clean_environment):
    app = app_for(sign_in_attempts=100)
    async with client_for(app) as client:
        for path in PROTECTED:
            for headers in [{}, {"Authorization": "Bearer wrong"}, {"Authorization": f"Basic {TOKEN}"},
                            {"Authorization": TOKEN}, {"Cookie": f"{COOKIE}=1.2"}]:
                response = await client.get(path, headers=headers)
                assert response.status_code == 401, (path, headers)
                assert response.json()["error"]["code"] == "authentication_required"
                assert response.headers["WWW-Authenticate"] == "Bearer"
        # The body of an unauthenticated request is never parsed.
        rejected = await client.post("/api/v1/runs", content=b"{not json", headers={"Content-Type": "application/json"})
        assert rejected.status_code == 401
        for path in ["/health", "/openapi.json", "/docs"]:
            assert (await client.get(path)).status_code == 200
        schemes = (await client.get("/openapi.json")).json()["components"]["securitySchemes"]
        assert schemes["HTTPBearer"]["scheme"] == "bearer"
        assert (await client.get("/api/v1/runs", headers=AUTH)).json() == {"runs": []}
        assert (await client.get("/api/v1/runs", headers={"Authorization": f"bearer  {TOKEN}"})).status_code == 200


async def test_sign_in_sets_a_protected_cookie_and_sign_out_clears_it(clean_environment):
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(JsonFormatter())
    logging.getLogger("orchiraa").addHandler(handler)
    try:
        async with client_for(app_for()) as client:
            wrong = await client.post("/api/v1/session", json={"token": TOKEN + "x"})
            assert wrong.status_code == 401 and wrong.json()["error"]["code"] == "invalid_token"
            assert "set-cookie" not in wrong.headers
            invalid = await client.post("/api/v1/session", json={"token": TOKEN, "extra": 1})
            assert invalid.status_code == 422 and TOKEN not in invalid.text
            assert "token" in invalid.json()["error"]["message"]
            signed = await client.post("/api/v1/session", json={"token": TOKEN})
            assert signed.status_code == 204
            cookie = signed.headers["set-cookie"].lower()
            assert "httponly" in cookie and "samesite=strict" in cookie and "max-age=43200" in cookie
            assert "path=/" in cookie and "secure" not in cookie and TOKEN not in signed.headers["set-cookie"]
            assert (await client.get("/api/v1/runs")).status_code == 200
            out = await client.delete("/api/v1/session")
            assert out.status_code == 204 and 'max-age=0' in out.headers["set-cookie"].lower()
            assert (await client.get("/api/v1/runs")).status_code == 401
    finally:
        logging.getLogger("orchiraa").removeHandler(handler)
    assert TOKEN not in stream.getvalue() and "session" in stream.getvalue()


async def test_https_sessions_get_a_secure_cookie(clean_environment):
    app = app_for(allowed_hosts=["secure.test"])
    async with client_for(app, "https://secure.test") as client:
        signed = await client.post("/api/v1/session", json={"token": TOKEN})
    assert "secure" in signed.headers["set-cookie"].lower()


def test_session_values_expire_and_resist_tampering():
    credentials = Credentials(SecretStr(TOKEN), 60)
    value = credentials.issue()
    expires, signature = value.split(".")
    assert credentials.session_ok(value)
    assert not Credentials(SecretStr(TOKEN + "y"), 60).session_ok(value)
    later = str(int(expires) + 1000)
    for forged in [f"{later}.{signature}", f"{expires}.{signature[:-1]}{'1' if signature[-1] == '0' else '0'}", f"{expires}.", "", "x.y", f"-1.{signature}",
                   f"{'9' * 20}.{signature}"]:
        assert not credentials.session_ok(forged), forged
    old = str(int(time()) - 1)
    assert not credentials.session_ok(f"{old}.{credentials._sign(old)}")


@pytest.mark.parametrize("host,allowed", [
    ("api.test", True), ("API.TEST:8000", True), ("evil.example", False), ("api.test.evil.example", False),
    ("", False), ("[::1", False), ("api.test@evil.example", False),
])
async def test_only_known_host_names_are_served(clean_environment, host, allowed):
    async with client_for(app_for(), headers=AUTH) as client:
        for path in ["/health", "/api/v1/runs"]:
            response = await client.get(path, headers={"Host": host})
            if allowed:
                assert response.status_code == 200
            else:
                assert response.status_code == 400 and response.json()["error"]["code"] == "host_denied"


async def test_default_hosts_are_loopback_names(clean_environment, monkeypatch):
    monkeypatch.delenv("ORCHIRAA_ALLOWED_HOSTS")
    app = app_for()
    assert app.state.settings.allowed_hosts == ["127.0.0.1", "localhost", "::1"]
    async with client_for(app) as client:
        for host, status in [("127.0.0.1:8000", 200), ("localhost", 200), ("[::1]:8000", 200), ("api.test", 400)]:
            assert (await client.get("/health", headers={"Host": host})).status_code == status


async def test_browser_preflight_allows_credentials(clean_environment):
    async with client_for(app_for(cors_origins=["http://127.0.0.1:3000"])) as client:
        response = await client.options("/api/v1/runs", headers={
            "Origin": "http://127.0.0.1:3000", "Access-Control-Request-Method": "DELETE",
            "Access-Control-Request-Headers": "authorization,content-type"})
        assert response.status_code == 200
        assert response.headers["Access-Control-Allow-Credentials"] == "true"
        assert response.headers["Access-Control-Allow-Origin"] == "http://127.0.0.1:3000"
        assert "DELETE" in response.headers["Access-Control-Allow-Methods"]


def test_startup_needs_a_strong_token(clean_environment, monkeypatch):
    monkeypatch.delenv("ORCHIRAA_API_TOKEN")
    with pytest.raises(RuntimeError, match="ORCHIRAA_API_TOKEN"):
        create_app(Settings(_env_file=None, model="test"))
    for weak in ["short", "x" * 31, "has space " + "x" * 32, "é" * 40, "x" * 257]:
        with pytest.raises(ValidationError) as error:
            Settings(_env_file=None, model="test", api_token=weak)
        assert weak not in str(error.value)
    for hosts in [[], ["*"], ["a/b"], [" "]]:
        with pytest.raises(ValidationError):
            Settings(_env_file=None, model="test", allowed_hosts=hosts)
