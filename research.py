"""Web research hands. Works with whichever key you add to .env:
  EXA_API_KEY     (recommended: most accurate in independent tests, returns page text)
  TAVILY_API_KEY  (fallback)
Full pages are read with Jina Reader (r.jina.ai, no key needed; only the page URL is sent).

Quality loop: search -> read the best pages in full -> facts must cite a link ->
facts found on 2+ independent sites are marked confirmed.
Only cleaned, non-private task text is ever used as a query.
"""
import json
import os
import urllib.parse
import urllib.request

from dotenv import load_dotenv

load_dotenv(os.path.join(os.path.dirname(__file__), ".env"))


def provider() -> str:
    if os.environ.get("EXA_API_KEY"):
        return "exa"
    if os.environ.get("TAVILY_API_KEY"):
        return "tavily"
    return ""


def available() -> bool:
    return bool(provider())


def _post(url: str, body: dict, headers: dict) -> dict:
    req = urllib.request.Request(url, data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json", **headers})
    with urllib.request.urlopen(req, timeout=40) as r:
        return json.loads(r.read())


def search(query: str, max_results: int = 5) -> list:
    """Return [{title, url, content}] for a query."""
    q = query[:380]
    if provider() == "exa":
        data = _post("https://api.exa.ai/search",
                     {"query": q, "numResults": max_results, "type": "auto",
                      "contents": {"text": {"maxCharacters": 2500}}},
                     {"x-api-key": os.environ["EXA_API_KEY"]})
        return [{"title": x.get("title", ""), "url": x.get("url", ""),
                 "content": (x.get("text") or "")[:2500], "date": x.get("publishedDate", "")}
                for x in data.get("results", [])]
    data = _post("https://api.tavily.com/search", {"query": q, "max_results": max_results, "search_depth": "basic"},
                 {"Authorization": f"Bearer {os.environ['TAVILY_API_KEY']}"})
    return [{"title": x.get("title", ""), "url": x.get("url", ""), "content": x.get("content", "")[:1500], "date": ""}
            for x in data.get("results", [])]


def read_page(url: str, limit: int = 6000) -> str:
    """Full page as plain text/markdown via Jina Reader (free, no key)."""
    req = urllib.request.Request("https://r.jina.ai/" + url, headers={"Accept": "text/plain"})
    try:
        with urllib.request.urlopen(req, timeout=40) as r:
            return r.read().decode("utf-8", "ignore")[:limit]
    except Exception:
        return ""


def gather(query: str) -> str:
    """Search, then read the top 2 pages in full if the snippet is thin. Returns a sources block."""
    hits = search(query)
    for h in hits[:2]:
        if len(h["content"]) < 1200:
            full = read_page(h["url"])
            if full:
                h["content"] = full
    return "\n\n".join(f"[{i + 1}] {h['title']} — {h['url']}" + (f" (published {h['date'][:10]})" if h.get("date") else "")
                       + f"\n{h['content'][:3500]}" for i, h in enumerate(hits))
