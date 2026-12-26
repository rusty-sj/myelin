"""Web research hands: Tavily search (your own key in .env as TAVILY_API_KEY).

Only cleaned, non-private task text is ever used as a search query.
"""
import json
import os
import urllib.request

from dotenv import load_dotenv

load_dotenv(os.path.join(os.path.dirname(__file__), ".env"))
URL = "https://api.tavily.com/search"


def available() -> bool:
    return bool(os.environ.get("TAVILY_API_KEY"))


def search(query: str, max_results: int = 5) -> list:
    """Return [{title, url, content}] for a query."""
    body = json.dumps({"query": query[:380], "max_results": max_results, "search_depth": "basic"}).encode()
    req = urllib.request.Request(URL, data=body, headers={
        "Content-Type": "application/json", "Authorization": f"Bearer {os.environ['TAVILY_API_KEY']}"})
    with urllib.request.urlopen(req, timeout=30) as r:
        data = json.loads(r.read())
    return [{"title": x.get("title", ""), "url": x.get("url", ""), "content": x.get("content", "")[:700]}
            for x in data.get("results", [])]
