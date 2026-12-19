import sqlite3
from array import array
from datetime import datetime, timezone
from typing import NamedTuple
from uuid import UUID

from app.core.errors import KnowledgeError
from app.schemas.knowledge import DocumentKind, DocumentSummary

# A None scope matches every row; any other value only rows that owner created.
OWNED = "(? IS NULL OR owner = ?)"
COLUMNS = "document_id, kind, title, media_type, run_id, characters, chunk_count, embed_model, created_at"


class Passage(NamedTuple):
    title: str
    kind: str
    position: int
    text: str
    vector: bytes


def pack(vector: list[float]) -> bytes:
    return array("f", vector).tobytes()


def unpack(data: bytes) -> array:
    vector = array("f")
    vector.frombytes(data)
    return vector


class KnowledgeStore:
    """Documents and their chunk embeddings. Shares the run database connection, which holds an exclusive lock."""

    def __init__(self, db: sqlite3.Connection, max_documents: int, max_chunks: int):
        self.db = db
        self.max_documents = max_documents
        self.max_chunks = max_chunks

    def add(self, document_id: UUID, kind: DocumentKind, title: str, media_type: str, run_id: UUID | None,
            model: str, characters: int, chunks: list[tuple[str, list[float]]], owner: str | None = None) -> None:
        """Save a document with its chunks. Old run memories make room; uploads are never removed for space."""
        with self.db:
            while not self._fits(len(chunks)):
                oldest = self.db.execute("SELECT document_id FROM documents WHERE kind = 'run' "
                                         "ORDER BY position LIMIT 1").fetchone()
                if oldest is None:
                    raise KnowledgeError("knowledge_capacity_reached")
                self.db.execute("DELETE FROM documents WHERE document_id = ?", oldest)
            self.db.execute(
                "INSERT INTO documents (document_id, kind, title, media_type, run_id, embed_model, dimensions, "
                "characters, chunk_count, created_at, owner) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (str(document_id), kind, title, media_type, str(run_id) if run_id else None, model,
                 len(chunks[0][1]), characters, len(chunks), datetime.now(timezone.utc).isoformat(), owner))
            self.db.executemany("INSERT INTO chunks (document_id, position, text, vector) VALUES (?, ?, ?, ?)",
                                [(str(document_id), i, text, pack(vector)) for i, (text, vector) in enumerate(chunks)])

    def _fits(self, chunks: int) -> bool:
        documents, = self.db.execute("SELECT COUNT(*) FROM documents").fetchone()
        stored, = self.db.execute("SELECT COUNT(*) FROM chunks").fetchone()
        return documents < self.max_documents and stored + chunks <= self.max_chunks

    def has_run(self, run_id: UUID) -> bool:
        return self.db.execute("SELECT 1 FROM documents WHERE run_id = ?", (str(run_id),)).fetchone() is not None

    def recent(self, limit: int, model: str | None, kind: DocumentKind | None = None,
               scope: str | None = None) -> list[DocumentSummary]:
        """Newest first. A None scope sees every document; otherwise only those the scope owns."""
        rows = self.db.execute(f"SELECT {COLUMNS} FROM documents WHERE (? IS NULL OR kind = ?) "
                               f"AND {OWNED} ORDER BY position DESC LIMIT ?", (kind, kind, scope, scope, limit))
        return [self._summary(row, model) for row in rows]

    def get(self, document_id: UUID, model: str | None) -> DocumentSummary:
        row = self.db.execute(f"SELECT {COLUMNS} FROM documents WHERE document_id = ?",
                              (str(document_id),)).fetchone()
        if row is None:
            raise KnowledgeError("document_not_found")
        return self._summary(row, model)

    def delete(self, document_id: UUID, scope: str | None = None) -> None:
        with self.db:
            if not self.db.execute(f"DELETE FROM documents WHERE document_id = ? AND {OWNED}",
                                   (str(document_id), scope, scope)).rowcount:
                raise KnowledgeError("document_not_found")

    def searchable(self, kind: DocumentKind, model: str, scope: str | None = None) -> bool:
        return self.db.execute(f"SELECT 1 FROM documents WHERE kind = ? AND embed_model = ? AND {OWNED} LIMIT 1",
                               (kind, model, scope, scope)).fetchone() is not None

    def passages(self, kind: DocumentKind, model: str, dimensions: int, scope: str | None = None) -> list[Passage]:
        rows = self.db.execute(
            "SELECT d.title, d.kind, c.position, c.text, c.vector FROM chunks c JOIN documents d USING (document_id) "
            f"WHERE d.kind = ? AND d.embed_model = ? AND d.dimensions = ? AND {OWNED}",
            (kind, model, dimensions, scope, scope))
        return [Passage(*row) for row in rows]

    @staticmethod
    def _summary(row: tuple, model: str | None) -> DocumentSummary:
        document_id, kind, title, media_type, run_id, characters, chunks, embed_model, created = row
        return DocumentSummary(document_id=UUID(document_id), kind=kind, title=title, media_type=media_type,
                               run_id=UUID(run_id) if run_id else None, characters=characters, chunk_count=chunks,
                               embed_model=embed_model, searchable=embed_model == model,
                               created_at=datetime.fromisoformat(created))
