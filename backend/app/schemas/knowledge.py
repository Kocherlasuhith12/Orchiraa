from datetime import datetime
from typing import Literal
from uuid import UUID

from app.schemas.workflow import StrictRecord

DocumentKind = Literal["upload", "run"]
MediaType = Literal["text/plain", "text/markdown", "application/pdf"]


class DocumentSummary(StrictRecord):
    document_id: UUID
    kind: DocumentKind
    title: str
    media_type: MediaType
    # The saved run a memory came from. Uploads have none.
    run_id: UUID | None
    characters: int
    chunk_count: int
    embed_model: str
    # False when the document was embedded with a model other than the configured one.
    searchable: bool
    created_at: datetime


class DocumentList(StrictRecord):
    enabled: bool
    embed_model: str | None
    documents: list[DocumentSummary]
