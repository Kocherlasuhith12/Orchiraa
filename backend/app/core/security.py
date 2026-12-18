import hmac
from hashlib import sha256
from time import time

from pydantic import SecretStr

COOKIE = "orchiraa_session"
# These paths answer without credentials. The sign-in route checks the token itself.
OPEN_PATHS = frozenset({"/health", "/docs", "/docs/oauth2-redirect", "/openapi.json", "/api/v1/session"})


class Credentials:
    """Checks the owner token and the session cookies derived from it."""

    def __init__(self, token: SecretStr, session_seconds: int):
        self.key = token.get_secret_value().encode()
        self.session_seconds = session_seconds

    def token_ok(self, candidate: str) -> bool:
        return hmac.compare_digest(candidate.encode(), self.key)

    def bearer_ok(self, header: str | None) -> bool:
        scheme, _, value = (header or "").partition(" ")
        return scheme.lower() == "bearer" and self.token_ok(value.strip())

    def issue(self) -> str:
        """A session value carries its expiry and a signature, so it survives restarts until it expires."""
        expires = str(int(time()) + self.session_seconds)
        return f"{expires}.{self._sign(expires)}"

    def session_ok(self, value: str | None) -> bool:
        expires, _, signature = (value or "").partition(".")
        return (expires.isdecimal() and len(expires) < 16 and int(expires) > time()
                and hmac.compare_digest(signature, self._sign(expires)))

    def _sign(self, expires: str) -> str:
        return hmac.new(self.key, b"session:" + expires.encode(), sha256).hexdigest()
