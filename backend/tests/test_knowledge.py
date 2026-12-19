import asyncio
import json
import re
import sqlite3
import zlib
from contextlib import asynccontextmanager
from uuid import uuid4

import httpx
import pytest

from app.api.routes import get_provider
from app.core.config import Settings
from app.core.errors import KnowledgeError, ProviderFailure
from app.main import create_app
from app.providers.embeddings import OllamaEmbedder, OpenAICompatibleEmbedder, unit
from app.providers.ollama import OllamaProvider
from app.services.knowledge import chunk, extract, normalize
from app.storage.knowledge import KnowledgeStore
from app.storage.runs import RunStore
from conftest import AUTH
from test_research import Script
from test_stream import parse

pytestmark = pytest.mark.anyio
DOCS = "/api/v1/documents"
FACT = "Orchiraa field notes. The product of 17 and 23 is 391, checked by hand."


class Bag:
    """A deterministic embedder: word counts hashed into 64 buckets."""

    model = "fake-embed"

    def __init__(self):
        self.texts = []

    async def embed(self, texts):
        self.texts += texts
        vectors = []
        for text in texts:
            vector = [0.0] * 64
            for word in re.findall(r"[a-z0-9]+", text.lower()):
                vector[zlib.crc32(word.encode()) % 64] += 1
            vector[63] += 0.01
            vectors.append(vector)
        return unit(vectors, len(texts))


def pdf(text: str) -> bytes:
    """A one-page PDF with real text, built with a valid cross-reference table."""
    stream = f"BT /F1 12 Tf 20 100 Td ({text}) Tj ET".encode()
    objects = [b"<</Type/Catalog/Pages 2 0 R>>", b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
               b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 600 144]/Contents 4 0 R/Resources<</Font<</F1 5 0 R>>>>>>",
               b"<</Length %d>>stream\n" % len(stream) + stream + b"\nendstream",
               b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>"]
    out, offsets = bytearray(b"%PDF-1.4\n"), []
    for number, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % number + body + b"\nendobj\n"
    start = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer<</Size %d/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, start)
    return bytes(out)


@asynccontextmanager
async def server(handler=None, embed=True, **config):
    settings = Settings(_env_file=None, model="test", embed_model="fake-embed" if embed else None, **config)
    app = create_app(settings)
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler or Script()), base_url="http://ollama.test") as upstream:
        app.dependency_overrides[get_provider] = lambda: OllamaProvider(upstream, settings)
        async with app.router.lifespan_context(app):
            if embed:
                app.state.knowledge.embedder = Bag()
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://api.test",
                                         headers=AUTH) as client:
                client.app = app
                yield client


async def upload(client, body=FACT.encode(), title="Notes", media="text/plain"):
    return await client.post(DOCS, params={"title": title}, content=body, headers={"Content-Type": media})


def test_chunks_cover_text_within_size():
    text = normalize(" ".join(f"Sentence {i} about agents." for i in range(400)))
    pieces = chunk(text)
    assert len(pieces) > 5 and all(0 < len(p) <= 1000 for p in pieces)
    assert pieces[0].startswith("Sentence 0") and pieces[-1].endswith("Sentence 399 about agents.")
    # Consecutive chunks overlap, so a fact on a boundary survives in one of them.
    assert all(a[-40:].split()[-1] in b for a, b in zip(pieces, pieces[1:]))
    assert normalize("a\x00b\r\n\r\n\r\nc\t\td") == "a b\n\nc d"


async def test_extract_text_markdown_and_pdf():
    assert await extract("\ufeff# Title\n\nBody".encode(), "text/markdown") == "# Title\n\nBody"
    assert "Hello PDF text" in await extract(pdf("Hello PDF text"), "application/pdf")
    for body, media, code in [(b"\xff\xfe\x00", "text/plain", "document_unreadable"),
                              (b"  \n\t ", "text/plain", "document_empty"),
                              (b"%PDF-1.4 broken", "application/pdf", "document_unreadable"),
                              (b"x " * 130_000, "text/plain", "document_too_long")]:
        with pytest.raises(KnowledgeError) as exc:
            await extract(body, media)
        assert exc.value.code == code


@pytest.mark.parametrize("kind", ["ollama", "openai"])
async def test_embedding_adapters(kind):
    seen = []

    def reply(request):
        seen.append((request.url.path, json.loads(request.content)))
        if kind == "ollama":
            return httpx.Response(200, json={"model": "e", "embeddings": [[3, 4], [0, 2]]})
        return httpx.Response(200, json={"data": [{"index": 1, "embedding": [0, 2]}, {"index": 0, "embedding": [3, 4]}]})

    settings = Settings(_env_file=None, model="m", embed_model="e")
    base = "http://x.test" if kind == "ollama" else "http://x.test/v1/"
    async with httpx.AsyncClient(transport=httpx.MockTransport(reply), base_url=base) as client:
        embedder = (OllamaEmbedder if kind == "ollama" else OpenAICompatibleEmbedder)(client, settings)
        assert await embedder.embed(["a", "b"]) == [[0.6, 0.8], [0.0, 1.0]]
    assert seen[0][0] == ("/api/embed" if kind == "ollama" else "/v1/embeddings")
    assert seen[0][1]["model"] == "e" and seen[0][1]["input"] == ["a", "b"]


@pytest.mark.parametrize("status,payload,error", [
    (404, {"error": "model not found"}, "embedding_model_missing"),
    (200, {"embeddings": [[1, 0]]}, "provider_failure"),
    (200, {"embeddings": [[1, 0], [1]]}, "provider_failure"),
    (200, {"embeddings": [[0, 0], [1, 0]]}, "provider_failure"),
    (200, {"embeddings": [["nan", 1], [1, 0]]}, "provider_failure"),
    (500, {}, "provider_failure")])
async def test_embedding_failures(status, payload, error):
    settings = Settings(_env_file=None, model="m", embed_model="e")
    transport = httpx.MockTransport(lambda request: httpx.Response(status, json=payload))
    async with httpx.AsyncClient(transport=transport, base_url="http://x.test") as client:
        with pytest.raises((KnowledgeError, ProviderFailure)) as exc:
            await OllamaEmbedder(client, settings).embed(["a", "b"])
    assert exc.value.code == error


async def test_upload_list_search_and_delete(clean_environment):
    async with server() as client:
        response = await upload(client)
        assert response.status_code == 201, response.text
        document = response.json()
        assert document["kind"] == "upload" and document["chunk_count"] == 1 and document["searchable"]
        response = await upload(client, pdf("Agents cite PDF evidence"), "Paper", "application/pdf")
        assert response.status_code == 201 and response.json()["media_type"] == "application/pdf"
        listing = (await client.get(DOCS)).json()
        assert listing["enabled"] and listing["embed_model"] == "fake-embed"
        assert [d["title"] for d in listing["documents"]] == ["Paper", "Notes"]
        tools = {t["name"]: t["available"] for t in (await client.get("/api/v1/tools")).json()["tools"]}
        assert tools["document_search"] and not tools["run_memory_search"]
        hits = await client.app.state.knowledge.search("upload", "product of 17 and 23", 3)
        assert hits[0].title == "Notes · part 1" and "391" in hits[0].excerpt
        assert (await client.delete(f"{DOCS}/{document['document_id']}")).status_code == 204
        missing = await client.delete(f"{DOCS}/{document['document_id']}")
        assert missing.status_code == 404 and missing.json()["error"]["code"] == "document_not_found"
        hits = await client.app.state.knowledge.search("upload", "product of 17 and 23", 3)
        assert all("391" not in h.excerpt for h in hits)


async def test_search_reports_no_match(clean_environment):
    async with server(knowledge_min_score=0.99) as client:
        await upload(client)
        hit, = await client.app.state.knowledge.search("upload", "volcanoes", 3)
        assert hit.title == "Document search" and "No stored passage" in hit.excerpt


@pytest.mark.parametrize("media,params,size,status,code", [
    ("application/json", {"title": "x"}, 10, 415, "unsupported_media_type"),
    ("text/plain", {}, 10, 422, "invalid_request"),
    ("text/plain", {"title": "   "}, 10, 422, "invalid_request"),
    ("text/plain", {"title": "x"}, 4097, 413, "body_too_large")])
async def test_upload_boundaries(clean_environment, media, params, size, status, code):
    async with server(knowledge_max_upload_bytes=4096) as client:
        response = await client.post(DOCS, params=params, content=b"a" * size, headers={"Content-Type": media})
    assert response.status_code == status and response.json()["error"]["code"] == code


async def test_documents_off_without_embed_model(clean_environment):
    async with server(embed=False) as client:
        response = await upload(client)
        assert response.status_code == 503 and response.json()["error"]["code"] == "knowledge_disabled"
        assert (await client.get(DOCS)).json() == {"enabled": False, "embed_model": None, "documents": []}
        tools = {t["name"]: t["available"] for t in (await client.get("/api/v1/tools")).json()["tools"]}
        assert not tools["document_search"] and not tools["run_memory_search"]


async def test_capacity_keeps_uploads_and_evicts_old_memories(tmp_path):
    runs = RunStore(tmp_path / "k.db", 10)
    store = KnowledgeStore(runs.db, max_documents=3, max_chunks=10)
    vector = [1.0, 0.0]
    first, second = uuid4(), uuid4()
    store.add(uuid4(), "run", "old", "text/plain", first, "m", 1, [("a", vector)] * 4)
    store.add(uuid4(), "run", "new", "text/plain", second, "m", 1, [("b", vector)] * 4)
    store.add(uuid4(), "upload", "doc", "text/plain", None, "m", 1, [("c", vector)] * 4)
    # Twelve chunks would exceed ten, so the oldest memory goes first.
    assert not store.has_run(first) and store.has_run(second)
    store.add(uuid4(), "upload", "doc2", "text/plain", None, "m", 1, [("d", vector)] * 6)
    assert not store.has_run(second)
    with pytest.raises(KnowledgeError) as exc:
        store.add(uuid4(), "upload", "doc3", "text/plain", None, "m", 1, [("e", vector)])
    assert exc.value.code == "knowledge_capacity_reached"
    assert [d.title for d in store.recent(10, "m")] == ["doc2", "doc"]
    assert [d.searchable for d in store.recent(10, "other")] == [False, False]
    runs.close()


async def test_version_2_database_gains_document_tables(tmp_path):
    path = tmp_path / "old.db"
    store = RunStore(path, 10)
    store.create(uuid4(), "Kept", None)
    store.db.executescript("BEGIN; DROP INDEX runs_by_owner; ALTER TABLE runs DROP COLUMN owner; DROP TABLE tool_settings; DROP TABLE approvals; DROP TABLE templates; DROP TABLE agent_guidance; ALTER TABLE runs DROP COLUMN template_id; ALTER TABLE runs DROP COLUMN template_name; DROP TABLE chunks; DROP TABLE documents; DROP TABLE sessions; DROP TABLE users; "
                           "DROP TABLE audit; PRAGMA user_version = 2; COMMIT;")
    store.close()
    store = RunStore(path, 10)
    assert store.db.execute("PRAGMA user_version").fetchone()[0] == 7
    assert store.db.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0
    assert [r.objective for r in store.recent(5)] == ["Kept"]
    assert store.db.execute("SELECT COUNT(*) FROM documents").fetchone()[0] == 0
    store.close()
    db = sqlite3.connect(path)
    db.execute("PRAGMA user_version = 8")
    db.commit()
    db.close()
    with pytest.raises(RuntimeError):
        RunStore(path, 10)


class Pick(Script):
    """Chooses one knowledge tool instead of the calculator."""

    def __init__(self, tool, query):
        super().__init__()
        self.tool, self.query = tool, query

    def __call__(self, request):
        body = json.loads(request.content)
        if body["format"]["title"] == "ToolSelection":
            self.kinds.append("ToolSelection")
            answer = dict(task_id=1, calls=[dict(tool_name=self.tool, arguments={"query": self.query})])
            return httpx.Response(200, json={"done": True, "model": "test",
                                             "message": {"role": "assistant", "content": json.dumps(answer)}})
        return super().__call__(request)


async def finish(client, objective):
    run_id = (await client.post("/api/v1/runs", json={"objective": objective, "max_tasks": 1})).json()["run_id"]
    seen = parse((await client.get(f"/api/v1/runs/{run_id}/events")).text)
    live = client.app.state.runs.live.get(__import__("uuid").UUID(run_id))
    if live:
        await asyncio.wait({live.task})
    return run_id, seen[-1]


async def test_research_cites_documents_then_recalls_the_run(clean_environment):
    async with server(Pick("document_search", "product of 17 and 23")) as client:
        await upload(client)
        run_id, last = await finish(client, "Calculate")
        assert last["type"] == "run_completed", last
        report = last["result"]["final_report"]
        assert report["basis"] == ["model_generated_analysis", "stored_document_assisted_analysis"]
        assert {s["source_type"] for s in report["sources"]} == {"document_search"}
        memories = (await client.get(DOCS, params={"kind": "run"})).json()["documents"]
        assert [(m["title"], m["run_id"]) for m in memories] == [("Calculate", run_id)]
        tools = {t["name"]: t["available"] for t in (await client.get("/api/v1/tools")).json()["tools"]}
        assert tools["run_memory_search"]

    # The memory outlives the backend, and a later run can cite it.
    async with server(Pick("run_memory_search", "product 391")) as client:
        _, last = await finish(client, "Recall")
        assert last["type"] == "run_completed", last
        sources = last["result"]["final_report"]["sources"]
        assert {s["source_type"] for s in sources} == {"run_memory_search"}
        # Stream events leave out empty fields, so a memory shows no source_url at all.
        assert sources[0]["source_title"] == "Earlier run: Calculate" and "source_url" not in sources[0]


async def test_memory_off_and_index_failure_keep_the_run(clean_environment):
    async with server(memory_enabled=False) as client:
        _, last = await finish(client, "Calculate")
        assert last["type"] == "run_completed"
        assert (await client.get(DOCS, params={"kind": "run"})).json()["documents"] == []

    async with server() as client:
        async def broken(texts):
            raise ProviderFailure()
        client.app.state.knowledge.embedder.embed = broken
        run_id, last = await finish(client, "Calculate")
        assert last["type"] == "run_completed"
        assert (await client.get(f"/api/v1/runs/{run_id}")).json()["status"] == "completed"
        assert (await client.get(DOCS)).json()["documents"] == []


def test_empty_embed_model_means_off():
    assert Settings(_env_file=None, model="m", embed_model="").embed_model is None
