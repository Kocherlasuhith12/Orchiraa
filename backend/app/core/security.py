import hmac
from dataclasses import dataclass
from uuid import UUID

from pydantic import SecretStr

COOKIE = "orchiraa_session"
# These paths answer without credentials. The sign-in route checks credentials itself.
OPEN_PATHS = frozenset({"/health", "/api/v1/session", "/api/v1/register"})
DOC_PATHS = frozenset({"/docs", "/docs/oauth2-redirect", "/openapi.json"})


@dataclass(frozen=True)
class Principal:
    """Who sent a request. The API token is an administrator without an account."""

    kind: str
    role: str
    user_id: UUID | None = None
    username: str | None = None

    @property
    def actor(self) -> str:
        return self.username if self.username else "api-token"

    @property
    def owner(self) -> str | None:
        """Recorded on the runs and documents this principal creates. The API token owns them as None."""
        return str(self.user_id) if self.user_id else None

    @property
    def scope(self) -> str | None:
        """Whose runs and documents this principal may see: None means everyone's, for administrators."""
        if self.role == "admin":
            return None
        # Every non-admin has an account. Without one, match nothing rather than everything.
        return self.owner or "nobody"


TOKEN_PRINCIPAL = Principal(kind="token", role="admin")


class Credentials:
    """Checks the owner token in constant time."""

    def __init__(self, token: SecretStr, session_seconds: int):
        self.key = token.get_secret_value().encode()
        self.session_seconds = session_seconds

    def token_ok(self, candidate: str) -> bool:
        return hmac.compare_digest(candidate.encode(), self.key)

    def bearer_ok(self, header: str | None) -> bool:
        scheme, _, value = (header or "").partition(" ")
        return scheme.lower() == "bearer" and self.token_ok(value.strip())
