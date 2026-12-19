import io
import logging
from contextlib import asynccontextmanager

import httpx
import pytest
from pydantic import ValidationError

from app.api import accounts as accounts_api
from app.api import routes as main_api, studio as studio_api
from app.api.routes import get_provider
from app.core.config import Settings
from app.core.logging import JsonFormatter
from app.core.security import COOKIE, OPEN_PATHS
from app.main import create_app
from app.providers.ollama import OllamaProvider
from app.storage.runs import RunStore
from conftest import AUTH, TOKEN
from test_research import Script

pytestmark = pytest.mark.anyio
PASSWORD = "correct horse battery"


@asynccontextmanager
async def server(**config):
    """The real application with its lifespan. Yields a factory for clients that share it."""
    settings = Settings(_env_file=None, model="test", **config)
    app = create_app(settings)
    async with httpx.AsyncClient(transport=httpx.MockTransport(Script()), base_url="http://ollama.test") as upstream:
        app.dependency_overrides[get_provider] = lambda: OllamaProvider(upstream, settings)
        async with app.router.lifespan_context(app):
            clients = []

            def client(base="http://api.test", **options):
                made = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=base, **options)
                clients.append(made)
                return made

            client.app = app
            try:
                yield client
            finally:
                for made in clients:
                    await made.aclose()


async def make_user(owner, username, role, password=PASSWORD):
    response = await owner.post("/api/v1/users", json={"username": username, "password": password, "role": role})
    assert response.status_code == 201, response.text
    return response.json()


async def signed_in(client, username, password=PASSWORD):
    user = client()
    response = await user.post("/api/v1/session", json={"username": username, "password": password})
    assert response.status_code == 204, response.text
    return user


def test_every_route_states_a_role():
    """Authorization never depends on docs settings or on remembering a check inside a handler."""
    for router in (main_api.router, accounts_api.router, studio_api.router):
        for route in router.routes:
            roles = [getattr(d.dependency, "required_role", None) for d in route.dependencies]
            if route.path in OPEN_PATHS:
                assert not any(roles), route.path
            else:
                assert any(roles), (route.path, route.methods)


async def test_roles_limit_what_each_account_can_do(clean_environment):
    async with server() as client:
        owner = client(headers=AUTH)
        for name, role in [("vera@example.com", "viewer"), ("otto@example.com", "operator"), ("ada@example.com", "admin")]:
            await make_user(owner, name, role)
        viewer, operator, admin = [await signed_in(client, n) for n in ("vera@example.com", "otto@example.com", "ada@example.com")]
        me = (await viewer.get("/api/v1/me")).json()
        assert me["kind"] == "user" and me["username"] == "vera@example.com" and me["role"] == "viewer"
        assert (await owner.get("/api/v1/me")).json() == {"kind": "token", "user_id": None, "username": None,
                                                          "role": "admin"}
        cases = [("GET", "/api/v1/runs", None), ("GET", "/api/v1/documents", None), ("GET", "/api/v1/tools", None),
                 ("POST", "/api/v1/runs", {"objective": "Calculate", "max_tasks": 1}),
                 ("GET", "/api/v1/users", None), ("GET", "/api/v1/audit", None)]
        expected = {"vera@example.com": [200, 200, 200, 403, 403, 403], "otto@example.com": [200, 200, 200, 202, 403, 403],
                    "ada@example.com": [200, 200, 200, 409, 200, 200]}
        for name, session in zip(("vera@example.com", "otto@example.com", "ada@example.com"), (viewer, operator, admin)):
            got = [(await session.request(m, p, json=b)).status_code for m, p, b in cases]
            # The operator's run still holds the only model slot, so the admin's run is refused as busy.
            assert got == expected[name], (name, got)
        denied = await viewer.post("/api/v1/runs", json={"objective": "x"})
        assert denied.json()["error"] == {"code": "forbidden", "message": "Your role does not allow this action.",
                                          "request_id": denied.headers["X-Request-ID"]}
        upload = await viewer.post("/api/v1/documents", params={"title": "x"}, content=b"x",
                                   headers={"Content-Type": "text/plain"})
        assert upload.status_code == 403


async def test_sessions_end_on_sign_out_revocation_and_account_changes(clean_environment):
    async with server() as client:
        owner = client(headers=AUTH)
        user = await make_user(owner, "otto@example.com", "operator")
        first, second = await signed_in(client, "otto@example.com"), await signed_in(client, "otto@example.com")
        stolen = first.cookies[COOKIE]

        # Sign out ends the session on the server, so a copied cookie stops working too.
        assert (await first.delete("/api/v1/session")).status_code == 204
        thief = client(cookies={COOKIE: stolen})
        assert (await thief.get("/api/v1/runs")).status_code == 401
        assert (await second.get("/api/v1/runs")).status_code == 200

        # Sign out everywhere ends every session of the account.
        third = await signed_in(client, "otto@example.com")
        assert (await second.post("/api/v1/session/revoke", json={})).status_code == 204
        assert (await third.get("/api/v1/runs")).status_code == 401

        # A role change applies at once: the account signs in again with its new role.
        session = await signed_in(client, "otto@example.com")
        changed = await owner.patch(f"/api/v1/users/{user['user_id']}", json={"role": "viewer"})
        assert changed.status_code == 200 and changed.json()["role"] == "viewer"
        assert (await session.get("/api/v1/runs")).status_code == 401
        session = await signed_in(client, "otto@example.com")
        assert (await session.post("/api/v1/runs", json={"objective": "x"})).status_code == 403

        # A disabled account cannot sign in, and its sessions end.
        await owner.patch(f"/api/v1/users/{user['user_id']}", json={"disabled": True})
        assert (await session.get("/api/v1/runs")).status_code == 401
        refused = await client().post("/api/v1/session", json={"username": "otto@example.com", "password": PASSWORD})
        assert refused.status_code == 401 and refused.json()["error"]["code"] == "invalid_credentials"
        await owner.patch(f"/api/v1/users/{user['user_id']}", json={"disabled": False})
        assert (await owner.delete(f"/api/v1/users/{user['user_id']}")).status_code == 204
        assert (await owner.delete(f"/api/v1/users/{user['user_id']}")).json()["error"]["code"] == "user_not_found"

        # Sessions survive a restart only while they are valid; the token session is revocable too.
        token_session = client()
        assert (await token_session.post("/api/v1/session", json={"token": TOKEN})).status_code == 204
        assert (await token_session.get("/api/v1/users")).status_code == 200
        assert (await owner.post("/api/v1/session/revoke", json={})).status_code == 204
        assert (await token_session.get("/api/v1/users")).status_code == 401


async def test_password_rules_and_own_password_change(clean_environment):
    async with server(sign_in_attempts=3) as client:
        owner = client(headers=AUTH)
        for body, code in [({"username": "ab", "password": PASSWORD, "role": "viewer"}, "invalid_request"),
                           ({"username": "bad name", "password": PASSWORD, "role": "viewer"}, "invalid_request"),
                           ({"username": "carol@example.com", "password": PASSWORD, "role": "owner"}, "invalid_request"),
                           ({"username": "carol@example.com", "password": "short", "role": "viewer"}, "weak_password"),
                           ({"username": "carol@example.com", "password": "Mac@123", "role": "viewer"}, "weak_password"),
                           ({"username": "carol@example.com", "password": "x" * 101, "role": "viewer"}, "weak_password"),
                           ({"username": "carol@example.com", "password": "CAROL@EXAMPLE.COM", "role": "viewer"},
                            "weak_password"),
                           ({"username": "carol@example", "password": PASSWORD, "role": "viewer"}, "invalid_request"),
                           ({"username": "carol@@example.com", "password": PASSWORD, "role": "viewer"},
                            "invalid_request")]:
            response = await owner.post("/api/v1/users", json=body)
            assert response.json()["error"]["code"] == code, body
            assert PASSWORD not in response.text
        # 8 and 100 characters are the edges that pass.
        await make_user(owner, "eight@example.com", "viewer", "Mac@1234")
        await signed_in(client, "eight@example.com", "Mac@1234")
        await make_user(owner, "hundred@example.com", "viewer", "x" * 100)
        await make_user(owner, "carol@example.com", "viewer")
        taken = await owner.post("/api/v1/users", json={"username": "CAROL@example.com", "password": PASSWORD, "role": "viewer"})
        assert taken.status_code == 409 and taken.json()["error"]["code"] == "username_taken"

        session = await signed_in(client, "Carol@example.com")
        wrong = await session.post("/api/v1/me/password", json={"current_password": "nope", "new_password": "x" * 12})
        assert wrong.json()["error"]["code"] == "invalid_credentials"
        assert (await session.post("/api/v1/me/password", json={"current_password": PASSWORD,
                                                                 "new_password": "a new long password"})).status_code == 204
        # The browser that changed it stays signed in. The old password no longer works.
        assert (await session.get("/api/v1/me")).status_code == 200
        old = await client().post("/api/v1/session", json={"username": "carol@example.com", "password": PASSWORD})
        assert old.status_code == 401
        await signed_in(client, "carol@example.com", "a new long password")
        # The token has no password to change.
        assert (await owner.post("/api/v1/me/password", json={"current_password": "a", "new_password": "b"})).status_code == 403

        # Wrong passwords and unknown names count toward the same lockout.
        guest = client()
        for name in ["carol@example.com", "nobody@example.com"]:
            assert (await guest.post("/api/v1/session", json={"username": name, "password": "wrong"})).status_code == 401
        locked = await guest.post("/api/v1/session", json={"username": "carol@example.com", "password": "wrong"})
        locked = await guest.post("/api/v1/session", json={"username": "carol@example.com", "password": "a new long password"})
        assert locked.status_code == 429 and locked.json()["error"]["code"] == "too_many_attempts"

        for body in [{"token": TOKEN, "username": "carol@example.com", "password": PASSWORD}, {"username": "carol@example.com"}, {}]:
            assert (await client().post("/api/v1/session", json=body)).status_code == 422


async def test_audit_records_metadata_and_only_admins_read_it(clean_environment):
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(JsonFormatter())
    logging.getLogger("orchiraa").addHandler(handler)
    try:
        async with server(audit_max_events=100) as client:
            owner = client(headers=AUTH)
            await make_user(owner, "vera@example.com", "viewer")
            viewer = await signed_in(client, "vera@example.com")
            await viewer.post("/api/v1/runs", json={"objective": "secret objective"})
            await client().post("/api/v1/session", json={"username": "vera@example.com", "password": "typed-secret-password"})
            await client().get("/api/v1/runs", headers={"Authorization": "Bearer wrong-token-value"})
            await viewer.delete("/api/v1/session")
            log = (await owner.get("/api/v1/audit")).json()["events"]
            seen = [(e["event"], e["outcome"], e["actor"]) for e in reversed(log)]
            assert seen == [("user.created", "success", "api-token"), ("sign_in", "success", "vera@example.com"),
                            ("access", "denied", "vera@example.com"), ("sign_in", "failure", "vera@example.com"),
                            ("authentication", "failure", None), ("sign_out", "success", "vera@example.com")]
            assert log[3]["target"] == "POST /api/v1/runs" and log[3]["detail"] == {"required": "operator"}
            assert all(e["client"] and e["request_id"] for e in log)
            page = (await owner.get("/api/v1/audit", params={"limit": 2, "before": log[1]["id"]})).json()["events"]
            assert [e["id"] for e in page] == [log[2]["id"], log[3]["id"]]
            text = str(log) + str(client.app.state.accounts.db.execute("SELECT * FROM audit").fetchall())
            for secret in [PASSWORD, "typed-secret-password", "wrong-token-value", TOKEN, "secret objective"]:
                assert secret not in text
    finally:
        logging.getLogger("orchiraa").removeHandler(handler)
    for secret in [PASSWORD, "typed-secret-password", TOKEN]:
        assert secret not in stream.getvalue()


async def test_audit_log_is_capped(clean_environment):
    async with server(audit_max_events=100) as client:
        accounts = client.app.state.accounts
        for i in range(130):
            accounts.audit("test", "success", target=str(i))
        events = accounts.audit_events(500, None)
        assert len(events) == 100 and events[0].target == "129" and events[-1].target == "30"


async def test_security_headers(clean_environment):
    async with server(allowed_hosts=["api.test", "secure.test"]) as client:
        api = await client(headers=AUTH).get("/api/v1/runs")
        assert api.headers["Content-Security-Policy"].startswith("default-src 'none'")
        assert api.headers["X-Frame-Options"] == "DENY" and api.headers["X-Content-Type-Options"] == "nosniff"
        assert api.headers["Referrer-Policy"] == "no-referrer" and api.headers["Cache-Control"] == "no-store"
        assert "Strict-Transport-Security" not in api.headers
        # Errors written by the boundary itself carry them too.
        assert (await client().get("/api/v1/runs")).headers["X-Frame-Options"] == "DENY"
        docs = await client().get("/docs")
        assert "https://cdn.jsdelivr.net" in docs.headers["Content-Security-Policy"]
        secure = await client("https://secure.test").get("/health")
        assert secure.headers["Strict-Transport-Security"] == "max-age=31536000"


@pytest.mark.parametrize("environment,docs,anonymous,viewer,admin", [
    ("development", None, 200, 200, 200),
    ("development", "admin", 401, 403, 200),
    ("development", "off", 401, 404, 404),
    ("production", None, 401, 404, 404),
    ("production", "admin", 401, 403, 200),
])
async def test_api_docs_follow_the_environment(clean_environment, environment, docs, anonymous, viewer, admin):
    async with server(environment=environment, api_docs=docs) as client:
        owner = client(headers=AUTH)
        await make_user(owner, "vera@example.com", "viewer")
        reader = await signed_in(client, "vera@example.com")
        for path in ["/docs", "/openapi.json"]:
            assert (await client().get(path)).status_code == anonymous, path
            assert (await reader.get(path)).status_code == viewer, path
            assert (await owner.get(path)).status_code == admin, path
        # The API itself is unchanged: hidden docs neither open nor close any route.
        assert (await client().get("/api/v1/runs")).status_code == 401
        assert (await reader.get("/api/v1/runs")).status_code == 200
        assert (await reader.get("/api/v1/users")).status_code == 403


def test_production_refuses_public_docs():
    with pytest.raises(ValidationError, match="production"):
        Settings(_env_file=None, model="m", environment="production", api_docs="public")
    assert Settings(_env_file=None, model="m", environment="production", api_docs="").docs_mode == "off"
    assert Settings(_env_file=None, model="m").docs_mode == "public"


async def test_version_3_database_gains_accounts(tmp_path):
    path = tmp_path / "v3.db"
    store = RunStore(path, 10)
    store.db.executescript("BEGIN; DROP INDEX runs_by_owner; ALTER TABLE runs DROP COLUMN owner; ALTER TABLE documents DROP COLUMN owner; DROP TABLE tool_settings; DROP TABLE approvals; DROP TABLE templates; DROP TABLE agent_guidance; ALTER TABLE runs DROP COLUMN template_id; ALTER TABLE runs DROP COLUMN template_name; DROP TABLE sessions; DROP TABLE users; DROP TABLE audit; "
                           "PRAGMA user_version = 3; COMMIT;")
    store.close()
    store = RunStore(path, 10)
    assert store.db.execute("PRAGMA user_version").fetchone()[0] == 7
    assert store.db.execute("SELECT COUNT(*) FROM audit").fetchone()[0] == 0
    store.close()
