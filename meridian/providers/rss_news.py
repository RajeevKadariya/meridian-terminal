"""Curated RSS news aggregation.

Only metadata and short summaries are stored. Full article text is never
reproduced. Every item links to the original publisher.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import urlparse

from ..core.models import DataClass, NewsItem
from ..core.normalize import strip_html
from ..core.rate_limit import TokenBucket
from .base import Provider

log = logging.getLogger("meridian.news")

_TICKER_RE = re.compile(r"\b[A-Z]{1,5}\b")


class RssNewsProvider(Provider):
    id = "rss_news"
    name = "Curated public RSS feeds"
    data_class = DataClass.HISTORICAL
    capabilities = frozenset({"news"})
    key_env = None

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._feeds: list[dict] | None = None
        self._host_buckets: dict[str, TokenBucket] = {}

    def feeds(self) -> list[dict]:
        if self._feeds is None:
            raw = json.loads(self.settings.news_feeds_path.read_text(encoding="utf-8"))
            self._feeds = [f for f in raw if f.get("enabled", True)]
        return self._feeds

    async def _fetch_feed(self, feed: dict) -> list[NewsItem]:
        host = urlparse(feed["url"]).netloc
        bucket = self._host_buckets.get(host)
        if bucket is None:
            bucket = TokenBucket(1, float(feed.get("per_host_seconds", 2)))
            self._host_buckets[host] = bucket
        await bucket.acquire()
        try:
            result = await self.http.fetch(
                self.id,
                feed["url"],
                category="news",
                ttl_seconds=300,
                headers={"Accept": "application/rss+xml, application/xml, text/xml, */*"},
                timeout=12.0,
                max_retries=0,
            )
        except Exception as exc:
            log.warning("RSS feed %s failed: %s", feed["id"], exc)
            return []
        return self._parse(feed, result.body)

    def _parse(self, feed: dict, text: str) -> list[NewsItem]:
        try:
            root = ET.fromstring(text)
        except ET.ParseError:
            return []
        items: list[NewsItem] = []
        # RSS 2.0
        nodes = root.findall(".//item")
        if not nodes:
            # Atom
            nodes = root.findall(".//{http://www.w3.org/2005/Atom}entry")
        for node in nodes:
            title = self._text(node, "title") or self._text(node, "{http://www.w3.org/2005/Atom}title")
            link = self._text(node, "link") or self._atom_link(node)
            if not title or not link:
                continue
            published = (
                self._text(node, "pubDate")
                or self._text(node, "{http://www.w3.org/2005/Atom}published")
                or self._text(node, "{http://www.w3.org/2005/Atom}updated")
            )
            summary = (
                self._text(node, "description")
                or self._text(node, "{http://www.w3.org/2005/Atom}summary")
                or self._text(node, "content")
                or self._text(node, "{http://www.w3.org/2005/Atom}content")
            )
            items.append(
                NewsItem(
                    id=hashlib.sha256(link.encode("utf-8")).hexdigest()[:16],
                    title=strip_html(title, limit=240) or title,
                    url=link.strip(),
                    source=feed["name"],
                    published_at=self._iso_date(published),
                    summary=strip_html(summary, limit=400),
                    category=feed.get("category", "markets"),
                    symbols=[],
                )
            )
        return items

    @staticmethod
    def _text(node: ET.Element, tag: str) -> str | None:
        child = node.find(tag)
        if child is None:
            return None
        return (child.text or "").strip() or None

    @staticmethod
    def _atom_link(node: ET.Element) -> str | None:
        for link in node.findall("{http://www.w3.org/2005/Atom}link"):
            href = link.get("href")
            if href:
                return href
        return None

    @staticmethod
    def _iso_date(value: str | None) -> str | None:
        if not value:
            return None
        value = value.strip()
        try:
            dt = parsedate_to_datetime(value)
        except (TypeError, ValueError):
            try:
                dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
            except ValueError:
                return value
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")

    async def get_news(
        self,
        limit: int = 60,
        *,
        query: str | None = None,
        category: str | None = None,
    ) -> list[NewsItem]:
        feeds = self.feeds()
        if category:
            feeds = [f for f in feeds if f.get("category") == category]
        batches = await asyncio.gather(*(self._fetch_feed(f) for f in feeds))
        items = [item for batch in batches for item in batch]
        # De-duplicate by URL and by normalized title.
        seen_urls: set[str] = set()
        seen_titles: set[str] = set()
        unique: list[NewsItem] = []
        for item in items:
            key = re.sub(r"\W+", "", item.title.lower())[:120]
            if item.url in seen_urls or key in seen_titles:
                continue
            seen_urls.add(item.url)
            seen_titles.add(key)
            unique.append(item)
        if query:
            q = query.lower()
            unique = [
                item
                for item in unique
                if q in item.title.lower() or (item.summary and q in item.summary.lower())
            ]
        unique.sort(key=lambda i: i.published_at or "", reverse=True)
        return unique[:limit]

    def list_feeds(self) -> list[dict]:
        return [
            {
                "id": f["id"],
                "name": f["name"],
                "url": f["url"],
                "homepage": f.get("homepage"),
                "category": f.get("category"),
            }
            for f in self.feeds()
        ]
