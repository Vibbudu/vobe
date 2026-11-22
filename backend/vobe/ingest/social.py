from __future__ import annotations

import asyncio
import json
from typing import Any, Dict, List, Optional

import httpx
from bs4 import BeautifulSoup


class SocialIngestor:
    """Lightweight async metadata fetcher for portfolios, IndieHackers, ProductHunt, and X."""

    def __init__(self, timeout_seconds: float = 5.0) -> None:
        self.timeout = timeout_seconds

    async def ingest(
        self,
        portfolio_url: Optional[str] = None,
        x_handle: Optional[str] = None,
        indiehackers_url: Optional[str] = None,
        producthunt_url: Optional[str] = None,
    ) -> Dict[str, Any]:
        async with httpx.AsyncClient(
            timeout=self.timeout,
            follow_redirects=True,
            headers={"User-Agent": "Mozilla/5.0 (compatible; VOBE-Ingestor/1.0)"},
        ) as client:
            tasks = {
                "portfolio": self._fetch_html_metadata(client, portfolio_url),
                "indiehackers": self._fetch_html_metadata(client, indiehackers_url),
                "producthunt": self._fetch_html_metadata(client, producthunt_url),
                "x": self._fetch_x_oembed(client, x_handle),
            }
            results = await asyncio.gather(*tasks.values())
            return dict(zip(tasks.keys(), results))

    async def _fetch_html_metadata(
        self, client: httpx.AsyncClient, url: Optional[str]
    ) -> Optional[Dict[str, Any]]:
        if not url or not url.strip():
            return None
        normalized = url.strip()
        if not normalized.startswith(("http://", "https://")):
            normalized = f"https://{normalized}"

        try:
            resp = await client.get(normalized)
            if resp.status_code >= 400:
                return {"url": normalized, "status": f"http_{resp.status_code}"}

            soup = BeautifulSoup(resp.text, "html.parser")
            title = (soup.title.string or "").strip() if soup.title and soup.title.string else ""
            og_title = self._meta_content(soup, "property", "og:title")
            desc = self._meta_content(soup, "name", "description") or self._meta_content(
                soup, "property", "og:description"
            )
            headings = [
                h.get_text(" ", strip=True)[:120]
                for h in soup.find_all(["h1", "h2"])[:5]
                if h.get_text(strip=True)
            ]
            json_ld = self._extract_json_ld(soup)

            return {
                "url": normalized,
                "status": "ok",
                "title": og_title or title,
                "description": desc[:320],
                "headings": headings,
                "structured": json_ld[:3],
            }
        except Exception as exc:
            return {"url": normalized, "status": "unavailable", "error": type(exc).__name__}

    async def _fetch_x_oembed(
        self, client: httpx.AsyncClient, handle: Optional[str]
    ) -> Optional[Dict[str, Any]]:
        if not handle or not handle.strip():
            return None
        clean = handle.strip().lstrip("@").split("/")[-1]
        profile_url = f"https://x.com/{clean}"
        try:
            resp = await client.get(
                "https://publish.twitter.com/oembed",
                params={"url": profile_url, "omit_script": "true"},
            )
            if resp.status_code != 200:
                return {"handle": clean, "url": profile_url, "status": "unavailable"}
            data = resp.json()
            return {
                "handle": clean,
                "url": profile_url,
                "status": "ok",
                "author_name": data.get("author_name") or clean,
                "snippet": BeautifulSoup(data.get("html") or "", "html.parser").get_text(
                    " ", strip=True
                )[:240],
            }
        except Exception:
            return {"handle": clean, "url": profile_url, "status": "unavailable"}

    @staticmethod
    def _meta_content(soup: BeautifulSoup, attr: str, value: str) -> str:
        tag = soup.find("meta", attrs={attr: value})
        if tag and tag.get("content"):
            return str(tag["content"]).strip()
        return ""

    @staticmethod
    def _extract_json_ld(soup: BeautifulSoup) -> List[Dict[str, Any]]:
        items: List[Dict[str, Any]] = []
        for script in soup.find_all("script", attrs={"type": "application/ld+json"})[:3]:
            raw = script.string or ""
            try:
                parsed = json.loads(raw)
                if isinstance(parsed, dict):
                    items.append(
                        {
                            "type": parsed.get("@type"),
                            "name": parsed.get("name"),
                            "description": str(parsed.get("description") or "")[:200],
                        }
                    )
            except Exception:
                continue
        return items
