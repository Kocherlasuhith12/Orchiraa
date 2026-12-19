import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import NamedTuple
from uuid import UUID

from app.schemas.api import TokenUsage
from app.schemas.research import StreamEvent
from app.schemas.runs import RunStatus, RunSummary

SCHEMA = """
BEGIN;
CREATE TABLE runs (
    position INTEGER PRIMARY KEY,
    run_id TEXT NOT NULL UNIQUE,
    objective TEXT NOT NULL,
    max_tasks INTEGER,
    status TEXT NOT NULL,
    created_at TEXT NOT NULL,
    finished_at TEXT,
    token_usage TEXT
);
CREATE TABLE events (
    run_id TEXT NOT NULL REFERENCES runs (run_id) ON DELETE CASCADE,
    sequence INTEGER NOT NULL,
    type TEXT NOT NULL,
    data TEXT NOT NULL,
    PRIMARY KEY (run_id, sequence)
) WITHOUT ROWID;
{knowledge}
{accounts}
PRAGMA user_version = 4;
COMMIT;
"""
# Accounts, server-side sessions and the security audit log. A session with no user_id belongs to the API token.
ACCOUNTS = """
CREATE TABLE users (
    user_id TEXT PRIMARY KEY,
    username TEXT NOT NULL UNIQUE COLLATE NOCASE,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL,
    disabled INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);
CREATE TABLE sessions (
    session_hash TEXT PRIMARY KEY,
    user_id TEXT REFERENCES users (user_id) ON DELETE CASCADE,
    created_at TEXT NOT NULL,
    expires_at REAL NOT NULL
) WITHOUT ROWID;
CREATE INDEX sessions_by_user ON sessions (user_id);
CREATE TABLE audit (
    position INTEGER PRIMARY KEY,
    at TEXT NOT NULL,
    event TEXT NOT NULL,
    outcome TEXT NOT NULL,
    actor TEXT,
    client TEXT,
    request_id TEXT,
    target TEXT,
    detail TEXT
);
"""
# Uploaded documents and remembered runs, cut into chunks with one embedding each.
KNOWLEDGE = """
CREATE TABLE documents (
    position INTEGER PRIMARY KEY,
    document_id TEXT NOT NULL UNIQUE,
    kind TEXT NOT NULL,
    title TEXT NOT NULL,
    media_type TEXT NOT NULL,
    run_id TEXT UNIQUE,
    embed_model TEXT NOT NULL,
    dimensions INTEGER NOT NULL,
    characters INTEGER NOT NULL,
    chunk_count INTEGER NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE chunks (
    document_id TEXT NOT NULL REFERENCES documents (document_id) ON DELETE CASCADE,
    position INTEGER NOT NULL,
    text TEXT NOT NULL,
    vector BLOB NOT NULL,
    PRIMARY KEY (document_id, position)
) WITHOUT ROWID;
"""
SCHEMA = SCHEMA.replace("{knowledge}", KNOWLEDGE).replace("{accounts}", ACCOUNTS)
# Version 2 (0.9.0) adds measured token totals. Runs saved before it keep NULL: their usage was never measured.
MIGRATE_1_TO_2 = """
BEGIN;
ALTER TABLE runs ADD COLUMN token_usage TEXT;
PRAGMA user_version = 2;
COMMIT;
"""
# Version 3 (0.10.0) adds documents and run memory.
MIGRATE_2_TO_3 = f"""
BEGIN;
{KNOWLEDGE}
PRAGMA user_version = 3;
COMMIT;
"""
# Version 4 (0.11.0) adds accounts, revocable sessions and the audit log.
MIGRATE_3_TO_4 = f"""
BEGIN;
{ACCOUNTS}
PRAGMA user_version = 4;
COMMIT;
"""
# Version 5 (0.12.0) adds workflow templates, agent guidance and approvals of tool calls.
MIGRATE_4_TO_5 = """
BEGIN;
ALTER TABLE runs ADD COLUMN template_id TEXT;
ALTER TABLE runs ADD COLUMN template_name TEXT;
CREATE TABLE templates (
    template_id TEXT PRIMARY KEY,
    name TEXT NOT NULL UNIQUE COLLATE NOCASE,
    config TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
) WITHOUT ROWID;
CREATE TABLE agent_guidance (
    agent TEXT PRIMARY KEY,
    guidance TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    updated_by TEXT
) WITHOUT ROWID;
CREATE TABLE approvals (
    position INTEGER PRIMARY KEY,
    approval_id TEXT NOT NULL UNIQUE,
    run_id TEXT NOT NULL REFERENCES runs (run_id) ON DELETE CASCADE,
    task_id INTEGER NOT NULL,
    calls TEXT NOT NULL,
    status TEXT NOT NULL,
    created_at TEXT NOT NULL,
    decided_at TEXT,
    decided_by TEXT
);
CREATE INDEX approvals_by_status ON approvals (status);
PRAGMA user_version = 5;
COMMIT;
"""
# Version 6 (0.15.0) adds the switches an administrator uses to turn research tools off. No row means on.
MIGRATE_5_TO_6 = """
BEGIN;
CREATE TABLE tool_settings (
    tool TEXT PRIMARY KEY,
    enabled INTEGER NOT NULL,
    updated_at TEXT NOT NULL,
    updated_by TEXT
) WITHOUT ROWID;
PRAGMA user_version = 6;
COMMIT;
"""
# Version 7 (0.18.0) records who started each run and uploaded each document, so accounts that are not
# administrators see only their own. Rows from before it keep NULL, which only administrators see.
MIGRATE_6_TO_7 = """
BEGIN;
ALTER TABLE runs ADD COLUMN owner TEXT;
ALTER TABLE documents ADD COLUMN owner TEXT;
CREATE INDEX runs_by_owner ON runs (owner);
PRAGMA user_version = 7;
COMMIT;
"""
COLUMNS = "run_id, objective, max_tasks, status, created_at, finished_at, token_usage, template_id, template_name"


class SavedEvent(NamedTuple):
    sequence: int
    type: str
    data: str


class RunStore:
    """Saved runs and their progress events in one SQLite file.

    Calls are synchronous and short, so each one is atomic with respect to the event loop.
    """

    def __init__(self, path: Path, max_saved: int):
        self.max_saved = max_saved
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path, timeout=1)
        try:
            # The exclusive lock stops a second backend from marking this one's active runs as interrupted.
            self.db.execute("PRAGMA locking_mode = EXCLUSIVE")
            self.db.execute("PRAGMA journal_mode = WAL")
            self.db.execute("PRAGMA synchronous = NORMAL")
            self.db.execute("PRAGMA foreign_keys = ON")
            version = self.db.execute("PRAGMA user_version").fetchone()[0]
            if version == 0:
                self.db.executescript(SCHEMA)
                version = 4
            if version == 1:
                self.db.executescript(MIGRATE_1_TO_2)
                version = 2
            if version == 2:
                self.db.executescript(MIGRATE_2_TO_3)
                version = 3
            if version == 3:
                self.db.executescript(MIGRATE_3_TO_4)
                version = 4
            if version == 4:
                self.db.executescript(MIGRATE_4_TO_5)
                version = 5
            if version == 5:
                self.db.executescript(MIGRATE_5_TO_6)
                version = 6
            if version == 6:
                self.db.executescript(MIGRATE_6_TO_7)
                version = 7
            if version != 7:
                raise RuntimeError("The run database was created by a different Orchiraa version.")
        except sqlite3.Error:
            self.db.close()
            raise RuntimeError("The run database is in use by another backend, or it cannot be read.") from None
        except RuntimeError:
            self.db.close()
            raise

    def close(self) -> None:
        self.db.close()

    def create(self, run_id: UUID, objective: str, max_tasks: int | None,
               template_id: UUID | None = None, template_name: str | None = None, owner: str | None = None) -> None:
        with self.db:
            self.db.execute("INSERT INTO runs (run_id, objective, max_tasks, status, created_at, template_id, "
                            "template_name, owner) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                            (str(run_id), objective, max_tasks, "running", datetime.now(timezone.utc).isoformat(),
                             str(template_id) if template_id else None, template_name, owner))
            self.db.execute("DELETE FROM runs WHERE status != 'running' AND position NOT IN "
                            "(SELECT position FROM runs ORDER BY position DESC LIMIT ?)", (self.max_saved,))

    def append(self, event: StreamEvent, status: RunStatus) -> None:
        """Save one event. Any status other than running also ends the run."""
        with self.db:
            self.db.execute("INSERT INTO events (run_id, sequence, type, data) VALUES (?, ?, ?, ?)",
                            (str(event.execution_id), event.sequence, event.type, event.model_dump_json(exclude_none=True)))
            # Keep the latest running total, so stopped and failed runs still show what they used.
            usage = event.result.token_usage if event.result else event.token_usage
            if usage is not None:
                self.db.execute("UPDATE runs SET token_usage = ? WHERE run_id = ?",
                                (usage.model_dump_json(), str(event.execution_id)))
            if status != "running":
                self.db.execute("UPDATE runs SET status = ?, finished_at = ? WHERE run_id = ?",
                                (status, event.timestamp.isoformat(), str(event.execution_id)))

    def get(self, run_id: UUID, scope: str | None = None) -> RunSummary | None:
        """The run, if it exists and the scope may see it. A None scope sees every run."""
        row = self.db.execute(f"SELECT {COLUMNS} FROM runs WHERE run_id = ? AND (? IS NULL OR owner = ?)",
                              (str(run_id), scope, scope)).fetchone()
        return self._summary(row) if row else None

    def recent(self, limit: int, scope: str | None = None) -> list[RunSummary]:
        rows = self.db.execute(f"SELECT {COLUMNS} FROM runs WHERE ? IS NULL OR owner = ? ORDER BY position DESC "
                               "LIMIT ?", (scope, scope, limit))
        return [self._summary(row) for row in rows]

    def owner(self, run_id: UUID) -> str | None:
        row = self.db.execute("SELECT owner FROM runs WHERE run_id = ?", (str(run_id),)).fetchone()
        return row[0] if row else None

    def running(self) -> list[UUID]:
        return [UUID(row[0]) for row in self.db.execute("SELECT run_id FROM runs WHERE status = 'running'")]

    def events(self, run_id: UUID, after: int) -> list[SavedEvent]:
        rows = self.db.execute("SELECT sequence, type, data FROM events WHERE run_id = ? AND sequence > ? ORDER BY sequence",
                               (str(run_id), after))
        return [SavedEvent(*row) for row in rows]

    def last_sequence(self, run_id: UUID) -> int:
        return self.db.execute("SELECT COALESCE(MAX(sequence), 0) FROM events WHERE run_id = ?", (str(run_id),)).fetchone()[0]

    @staticmethod
    def _summary(row: tuple) -> RunSummary:
        run_id, objective, max_tasks, status, created, finished, usage, template_id, template_name = row
        return RunSummary(run_id=UUID(run_id), objective=objective, max_tasks=max_tasks, status=status,
                          created_at=datetime.fromisoformat(created),
                          finished_at=datetime.fromisoformat(finished) if finished else None,
                          token_usage=TokenUsage.model_validate_json(usage) if usage else None,
                          template_id=UUID(template_id) if template_id else None, template_name=template_name)
