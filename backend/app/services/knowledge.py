"""Uploaded documents and run memory: extraction, chunking, embedding and similarity search."""
import asyncio
import heapq
import io
import logging
import re
from operator import mul
from time import monotonic
from uuid import UUID, uuid4

from app.core.config import Settings
from app.core.errors import KnowledgeError
from app.providers.embeddings import Embedder
from app.schemas.knowledge import DocumentKind, DocumentList, DocumentSummary
from app.schemas.research import PublishedResearchReport
from app.storage.knowledge import KnowledgeStore, Passage, unpack
from app.tools.registry import Source

logger = logging.getLogger("orchiraa.knowledge")

UPLOAD_TYPES = ("text/plain", "text/markdown", "application/pdf")
CHUNK_CHARS = 1000
OVERLAP_CHARS = 150
MAX_CHARS = 250_000
BATCH = 16
PDF_SECONDS = 20
# Control characters other than tab and newline carry no meaning in a passage and can hide text from a reader.
CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")


def normalize(text: str) -> str:
    text = CONTROL.sub(" ", text.replace("\r\n", "\n").replace("\r", "\n"))
    text = re.sub(r"[ \t]+", " ", text)
    return re.sub(r"\n\s*\n+", "\n\n", text).strip()


def read_pdf(body: bytes) -> str:
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(body))
    if reader.is_encrypted:
        raise KnowledgeError("document_unreadable")
    pages, total = [], 0
    for page in reader.pages:
        text = page.extract_text() or ""
        total += len(text)
        if total > MAX_CHARS * 2:
            raise KnowledgeError("document_too_long")
        pages.append(text)
    return "\n\n".join(pages)


async def extract(body: bytes, media_type: str) -> str:
    if media_type == "application/pdf":
        try:
            # Parsing runs in a thread with a deadline. A thread cannot be stopped, but the request ends on time.
            text = await asyncio.wait_for(asyncio.to_thread(read_pdf, body), PDF_SECONDS)
        except KnowledgeError:
            raise
        except Exception:
            raise KnowledgeError("document_unreadable") from None
    else:
        try:
            text = body.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise KnowledgeError("document_unreadable") from None
    text = normalize(text)
    if not text:
        raise KnowledgeError("document_empty")
    if len(text) > MAX_CHARS:
        raise KnowledgeError("document_too_long")
    return text


def chunk(text: str, size: int = CHUNK_CHARS, overlap: int = OVERLAP_CHARS) -> list[str]:
    """Windows of at most size characters that end at a paragraph, sentence or word where possible."""
    pieces, start = [], 0
    while start < len(text):
        end = min(start + size, len(text))
        if end < len(text):
            floor = start + size // 2
            for mark in ("\n\n", ". ", " "):
                cut = text.rfind(mark, floor, end)
                if cut != -1:
                    end = cut + len(mark.rstrip(" ")) if mark != " " else cut
                    break
        if piece := text[start:end].strip():
            pieces.append(piece)
        if end >= len(text):
            break
        start = max(end - overlap, start + 1)
        space = text.find(" ", start, end)
        if space != -1:
            start = space + 1
    return pieces


def memory_text(report: PublishedResearchReport) -> str:
    parts = [report.title, report.executive_summary]
    parts += [f"{section.heading}\n{section.content}" for section in report.sections]
    parts += ["Key findings: " + "; ".join(report.key_findings), report.conclusion,
              "Limitations: " + "; ".join(report.limitations)]
    return normalize("\n\n".join(parts))


def best(query: list[float], passages: list[Passage], limit: int, floor: float) -> list[tuple[float, Passage]]:
    scored = ((sum(map(mul, query, unpack(p.vector))), p) for p in passages)
    return heapq.nlargest(limit, (pair for pair in scored if pair[0] >= floor), key=lambda pair: pair[0])


class KnowledgeBase:
    def __init__(self, store: KnowledgeStore, embedder: Embedder | None, settings: Settings):
        self.store = store
        self.embedder = embedder
        self.settings = settings

    @property
    def enabled(self) -> bool:
        return self.embedder is not None

    @property
    def remembers(self) -> bool:
        return self.enabled and self.settings.memory_enabled

    def _require(self) -> Embedder:
        if self.embedder is None:
            raise KnowledgeError("knowledge_disabled")
        return self.embedder

    async def _embed(self, texts: list[str]) -> list[list[float]]:
        embedder = self._require()
        vectors = []
        for i in range(0, len(texts), BATCH):
            vectors += await embedder.embed(texts[i:i + BATCH])
        return vectors

    async def _add(self, kind: DocumentKind, title: str, media_type: str, text: str,
                   run_id: UUID | None = None, owner: str | None = None) -> UUID:
        started = monotonic()
        pieces = chunk(text)
        # Check before embedding, so a full store does not cost a model call.
        if kind == "upload" and len(pieces) > self.store.max_chunks:
            raise KnowledgeError("knowledge_capacity_reached")
        vectors = await self._embed(pieces)
        document_id = uuid4()
        self.store.add(document_id, kind, title, media_type, run_id, self.embedder.model, len(text),
                       list(zip(pieces, vectors)), owner)
        logger.info("document.added", extra={"fields": {
            "document_id": str(document_id), "kind": kind, "chunk_count": len(pieces),
            "duration_ms": int((monotonic() - started) * 1000)}})
        return document_id

    async def upload(self, title: str, media_type: str, body: bytes, owner: str | None = None) -> DocumentSummary:
        self._require()
        text = await extract(body, media_type)
        document_id = await self._add("upload", title, media_type, text, owner=owner)
        return self.store.get(document_id, self.embedder.model)

    async def remember(self, run_id: UUID, objective: str, report: PublishedResearchReport,
                       owner: str | None = None) -> None:
        """Index a completed run's report, so later runs of the same owner can recall it."""
        if not self.remembers or self.store.has_run(run_id):
            return
        await self._add("run", objective[:200], "text/plain", memory_text(report), run_id, owner)

    # A scope of None covers every owner's documents, for administrators. Any other scope covers only its own.
    def catalog(self, limit: int, kind: DocumentKind | None, scope: str | None = None) -> DocumentList:
        model = self.embedder.model if self.embedder else None
        return DocumentList(enabled=self.enabled, embed_model=model,
                            documents=self.store.recent(limit, model, kind, scope))

    def delete(self, document_id: UUID, scope: str | None = None) -> None:
        self.store.delete(document_id, scope)

    def available(self, kind: DocumentKind, scope: str | None = None) -> bool:
        if kind == "run" and not self.remembers:
            return False
        return self.enabled and self.store.searchable(kind, self.embedder.model, scope)

    async def search(self, kind: DocumentKind, query: str, limit: int, scope: str | None = None) -> list[Source]:
        embedder = self._require()
        vector, = await embedder.embed([query])
        passages = self.store.passages(kind, embedder.model, len(vector), scope)
        hits = await asyncio.to_thread(best, vector, passages, limit, self.settings.knowledge_min_score)
        if not hits:
            # An honest empty result, so the analyst can say the documents do not cover the task.
            label = "Document search" if kind == "upload" else "Run memory"
            return [Source(title=label, excerpt="No stored passage matched this query closely enough.")]
        return [Source(title=(f"{p.title} · part {p.position + 1}" if kind == "upload"
                              else f"Earlier run: {p.title}")[:240], excerpt=p.text[:1200])
                for _, p in hits]
