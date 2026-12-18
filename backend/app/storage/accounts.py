import hashlib
import json
import secrets
import sqlite3
from datetime import datetime, timezone
from time import time
from uuid import UUID, uuid4

from app.core.errors import AuthError
from app.core.security import TOKEN_PRINCIPAL, Principal
from app.schemas.accounts import AuditEvent, User

USER_COLUMNS = "user_id, username, role, disabled, created_at"
MAX_SESSIONS_PER_USER = 20


def digest(value: str) -> str:
    # Only a hash of each session value is stored, so a copy of the database cannot sign anyone in.
    return hashlib.sha256(value.encode()).hexdigest()


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


class AccountStore:
    """Accounts, sessions and the audit log. Shares the run database connection."""

    def __init__(self, db: sqlite3.Connection, audit_max: int):
        self.db = db
        self.audit_max = audit_max

    # Accounts

    def create_user(self, username: str, password_hash: str, role: str) -> User:
        user_id = uuid4()
        try:
            with self.db:
                self.db.execute("INSERT INTO users (user_id, username, password_hash, role, created_at) "
                                "VALUES (?, ?, ?, ?, ?)", (str(user_id), username, password_hash, role, now()))
        except sqlite3.IntegrityError:
            raise AuthError("username_taken") from None
        return self.user(user_id)

    def register_user(self, username: str, password_hash: str, role: str) -> User:
        """Create a self-registered account. The first account of all becomes an administrator.

        The count and the insert run without an await between them, so two sign-ups cannot both be first.
        """
        first = self.db.execute("SELECT NOT EXISTS (SELECT 1 FROM users)").fetchone()[0]
        return self.create_user(username, password_hash, "admin" if first else role)

    def users(self) -> list[User]:
        return [self._user(row) for row in self.db.execute(f"SELECT {USER_COLUMNS} FROM users ORDER BY username")]

    def user(self, user_id: UUID) -> User:
        row = self.db.execute(f"SELECT {USER_COLUMNS} FROM users WHERE user_id = ?", (str(user_id),)).fetchone()
        if row is None:
            raise AuthError("user_not_found")
        return self._user(row)

    def login(self, username: str) -> tuple[User, str] | None:
        """The account and its password hash, for checking a sign-in."""
        row = self.db.execute(f"SELECT {USER_COLUMNS}, password_hash FROM users WHERE username = ?",
                              (username,)).fetchone()
        return (self._user(row[:5]), row[5]) if row else None

    def password_hash(self, user_id: UUID) -> str:
        row = self.db.execute("SELECT password_hash FROM users WHERE user_id = ?", (str(user_id),)).fetchone()
        if row is None:
            raise AuthError("user_not_found")
        return row[0]

    def update_user(self, user_id: UUID, role: str | None, disabled: bool | None, password_hash: str | None) -> User:
        """Change an account. Any change ends its sessions, so a new role or password applies at once."""
        self.user(user_id)
        with self.db:
            for column, value in (("role", role), ("disabled", None if disabled is None else int(disabled)),
                                  ("password_hash", password_hash)):
                if value is not None:
                    self.db.execute(f"UPDATE users SET {column} = ? WHERE user_id = ?", (value, str(user_id)))
            self.db.execute("DELETE FROM sessions WHERE user_id = ?", (str(user_id),))
        return self.user(user_id)

    def delete_user(self, user_id: UUID) -> None:
        with self.db:
            if not self.db.execute("DELETE FROM users WHERE user_id = ?", (str(user_id),)).rowcount:
                raise AuthError("user_not_found")

    # Sessions

    def open_session(self, principal: Principal, seconds: int) -> str:
        value = secrets.token_urlsafe(32)
        user = str(principal.user_id) if principal.user_id else None
        with self.db:
            self.db.execute("DELETE FROM sessions WHERE expires_at <= ?", (time(),))
            self.db.execute("INSERT INTO sessions (session_hash, user_id, created_at, expires_at) VALUES (?, ?, ?, ?)",
                            (digest(value), user, now(), time() + seconds))
            # Keep the newest sessions of each owner.
            self.db.execute("DELETE FROM sessions WHERE user_id IS ? AND session_hash NOT IN (SELECT session_hash "
                            "FROM sessions WHERE user_id IS ? ORDER BY expires_at DESC LIMIT ?)",
                            (user, user, MAX_SESSIONS_PER_USER))
        return value

    def session(self, value: str | None) -> Principal | None:
        if not value or len(value) > 128:
            return None
        row = self.db.execute(
            "SELECT s.user_id, u.username, u.role, u.disabled FROM sessions s LEFT JOIN users u USING (user_id) "
            "WHERE s.session_hash = ? AND s.expires_at > ?", (digest(value), time())).fetchone()
        if row is None:
            return None
        user_id, username, role, disabled = row
        if user_id is None:
            return TOKEN_PRINCIPAL
        if disabled:
            return None
        return Principal(kind="user", role=role, user_id=UUID(user_id), username=username)

    def close_session(self, value: str | None) -> None:
        if value:
            with self.db:
                self.db.execute("DELETE FROM sessions WHERE session_hash = ?", (digest(value),))

    def close_all(self, principal: Principal) -> int:
        """End every session of this account, or of the API token."""
        user = str(principal.user_id) if principal.user_id else None
        with self.db:
            return self.db.execute("DELETE FROM sessions WHERE user_id IS ?", (user,)).rowcount

    # Audit

    def audit(self, event: str, outcome: str, actor: str | None = None, client: str | None = None,
              request_id: UUID | None = None, target: str | None = None, **detail) -> None:
        with self.db:
            self.db.execute(
                "INSERT INTO audit (at, event, outcome, actor, client, request_id, target, detail) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (now(), event, outcome, actor, client, str(request_id) if request_id else None, target,
                 json.dumps(detail) if detail else None))
            self.db.execute("DELETE FROM audit WHERE position <= (SELECT MAX(position) FROM audit) - ?",
                            (self.audit_max,))

    def audit_events(self, limit: int, before: int | None) -> list[AuditEvent]:
        rows = self.db.execute(
            "SELECT position, at, event, outcome, actor, client, request_id, target, detail FROM audit "
            "WHERE position < ? ORDER BY position DESC LIMIT ?", (before or 2**62, limit))
        return [AuditEvent(id=r[0], at=datetime.fromisoformat(r[1]), event=r[2], outcome=r[3], actor=r[4],
                           client=r[5], request_id=UUID(r[6]) if r[6] else None, target=r[7],
                           detail=json.loads(r[8]) if r[8] else None) for r in rows]

    @staticmethod
    def _user(row: tuple) -> User:
        user_id, username, role, disabled, created = row
        return User(user_id=UUID(user_id), username=username, role=role, disabled=bool(disabled),
                    created_at=datetime.fromisoformat(created))
