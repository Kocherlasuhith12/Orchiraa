import asyncio
import html
import ipaddress
import json
import re
import socket
from typing import Protocol
from urllib.parse import urlsplit

import httpx
from pydantic import BaseModel, Field

from app.tools.registry import Calculation, CalculationResult, Clock, ClockResult, Search, Source, Tool, ToolError, ToolRegistry, ToolResult, calculate, clock


class WikiHit(BaseModel):
    pageid: int = Field(gt=0, strict=True)
    title: str
    index: int
    extract: str = ""


class BraveHit(BaseModel):
    title: str
    url: str
    description: str


class SearchProvider(Protocol):
    async def search(self, args: Search) -> ToolResult: ...


ENDPOINTS = {"wikipedia": ("en.wikipedia.org", "/w/api.php"),
             "brave": ("api.search.brave.com", "/res/v1/web/search")}


def is_public(address):
    if address.version == 6:
        # Transition formats can carry a private IPv4 destination inside a global IPv6 address.
        if int(address) >> 32 in (0, 0x0064FF9B << 64):
            return is_public(ipaddress.IPv4Address(int(address) & 0xFFFFFFFF))
        if address.sixtofour is not None:
            return is_public(address.sixtofour)
    return address.is_global and not address.is_multicast


async def public_address(host):
    records = await asyncio.get_running_loop().getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    addresses = [ipaddress.ip_address(r[4][0]) for r in records]
    if not addresses or not all(is_public(a) for a in addresses):
        raise ToolError("tool_destination_denied")
    return str(next((a for a in addresses if a.version == 4), addresses[0]))


async def retrieve(endpoint, params, timeout, headers=None):
    host, path = ENDPOINTS[endpoint]
    address = await public_address(host)
    # Pin the vetted connection address while verifying TLS for the allowlisted host.
    url = httpx.URL(scheme="https", host=address, path=path)
    identification = {"Host": host, "User-Agent": "Orchiraa/0.4 (https://github.com/Kocherlasuhith12/Orchiraa)",
                      "Accept-Encoding": "identity", "Accept": "application/json"}
    async with httpx.AsyncClient(trust_env=False, follow_redirects=False, timeout=timeout) as client:
        async with client.stream("GET", url, params=params, headers=identification | (headers or {}),
                                 extensions={"sni_hostname": host}) as response:
            if response.status_code != 200 or response.headers.get("content-encoding", "identity") != "identity":
                raise ToolError("tool_execution_failed", 502)
            data = bytearray()
            async for chunk in response.aiter_raw():
                if len(data) + len(chunk) > 65536:
                    raise ToolError("tool_response_too_large", 502)
                data.extend(chunk)
    return json.loads(data)


def plain(value):
    return html.unescape(re.sub(r"<[^<>]{0,256}>", "", value[:4096])).strip()


class BraveSearch:
    def __init__(self, key, timeout):
        self.key = key
        self.timeout = timeout

    async def search(self, args):
        # Unfiltered replies add news, videos and infoboxes that can exceed the byte cap.
        data = await retrieve("brave", {"q": args.query, "count": args.limit, "result_filter": "web"}, self.timeout,
                              {"X-Subscription-Token": self.key.get_secret_value()})
        sources = []
        for row in data["web"]["results"][:args.limit]:
            hit = BraveHit.model_validate(row)
            url = urlsplit(hit.url)
            if url.scheme in ("http", "https") and url.hostname and not (url.username or url.password):
                sources.append(Source(title=plain(hit.title)[:240], excerpt=plain(hit.description)[:1200], url=hit.url))
        return ToolResult(sources=sources)


DOCUMENT_TOOLS = {"document_search": "upload", "run_memory_search": "run"}


def knowledge_tools(knowledge, timeout, scope=None):
    """Read-only search over uploaded documents and earlier runs. Each is offered only when it has something to search.

    A scope limits both to one owner's documents and runs; None searches everyone's, for administrators.
    """
    tools = []
    for name, kind in DOCUMENT_TOOLS.items():
        async def search(args, kind=kind):
            return ToolResult(sources=await knowledge.search(kind, args.query, args.limit, scope))

        description = ("Search passages of documents the operator uploaded" if kind == "upload"
                       else "Recall reports of earlier completed research runs")
        tools.append(Tool(name, description, Search, search,
                          available=knowledge is not None and knowledge.available(kind, scope), timeout=timeout))
    return tools


def registry(settings, knowledge=None, scope=None):
    timeout = settings.research_tool_timeout_seconds
    provider: SearchProvider = BraveSearch(settings.brave_api_key, timeout)

    async def wikipedia(args):
        # Search snippets can be arbitrary fragments, so capture each article's introduction.
        data = await retrieve("wikipedia", {"action": "query", "generator": "search", "gsrsearch": args.query,
                              "gsrlimit": args.limit, "prop": "extracts", "exintro": 1, "explaintext": 1,
                              "exchars": 1000, "exlimit": "max", "format": "json", "formatversion": 2}, timeout)
        hits = sorted((WikiHit.model_validate(p) for p in data["query"]["pages"]), key=lambda hit: hit.index)
        return ToolResult(sources=[
            Source(title=hit.title, excerpt=hit.extract.strip()[:1200],
                   url=f"https://en.wikipedia.org/?curid={hit.pageid}")
            for hit in hits[:args.limit] if hit.extract.strip()])

    key = settings.brave_api_key
    enabled = settings.search_provider == "brave" and bool(
        key and re.fullmatch(r"[!-~]{1,512}", key.get_secret_value())
    )
    return ToolRegistry([Tool("calculator", "Evaluate a bounded arithmetic expression", Calculation, calculate, output_type=CalculationResult),
                         Tool("datetime", "Read the current time in an IANA timezone", Clock, clock, output_type=ClockResult),
                         Tool("wikipedia_search", "Retrieve introductions of matching Wikipedia articles", Search, wikipedia, True,
                              timeout=timeout),
                         Tool("web_search", "Retrieve web search snippets", Search, provider.search, True,
                              available=enabled, timeout=timeout),
                         *knowledge_tools(knowledge, timeout, scope)])
