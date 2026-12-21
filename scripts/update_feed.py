"""Daily high-signal reading digest fetcher for X creators & top thinkers.

Supports honest dual-source ingestion:
- X native posts (`source_kind="x_post"`):
  Priority: TWITTERAPI_IO_KEY -> X_BEARER_TOKEN -> RSSHUB_BASE_URL -> free community RSSHub.
  Optional engagement enrichment via api.fxtwitter.com (likes/retweets/replies/full text).
- Verified author essays (`source_kind="author_essay"`): 14 HTTP-200 RSS/Atom feeds.
- Community highlights (`source_kind="community"`): Hacker News (>200 pts) + WallstreetCN.

Optional Chinese LLM summarization:
  If GEMINI_API_KEY or OPENAI_API_KEY is set, upgrades up to 15 newly added top items
  with Chinese titles and 3 concise key takeaways.
"""

from __future__ import annotations

import hashlib
import html
import json
import math
import os
import re
import sys
import time
import xml.etree.ElementTree as ET
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import UTC, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, quote, urlencode, urlparse, urlunparse

import httpx

APP_ROOT = Path(__file__).resolve().parents[1]
SOURCES_PATH = APP_ROOT / "scripts" / "sources.json"
OUTPUT_PATH = APP_ROOT / "public" / "data" / "digest-snapshot.json"
BEIJING_TZ = timezone(timedelta(hours=8))

RETENTION_DAYS = 90
MAX_ITEMS = 600
MAX_FX_ENRICH = 18

CATEGORY_KEYWORDS: dict[str, tuple[str, ...]] = {
    "growth": (
        "habit", "habits", "learning", "learn", "mental model", "decision", "thinking",
        "mindset", "life", "career", "focus", "productivity", "wisdom", "philosophy",
        "curiosity", "writing", "discipline", "happiness", "growth", "leverage",
        "成长", "习惯", "思维", "决策", "学习", "认知", "人生", "效率", "自律", "方法论", "复盘", "读书",
    ),
    "wealth": (
        "wealth", "rich", "compounding", "compound", "money", "equity", "startup",
        "founder", "ownership", "capitalism", "freedom", "billion", "fortune",
        "psychology of money", "naval", "luck", "permissionless", "asset",
        "财富", "复利", "资产", "创业", "股权", "自由", "商业模式", "致富", "护城河", "长期主义",
    ),
    "personal_finance": (
        "saving", "savings", "budget", "retirement", "index fund", "etf", "allocation",
        "portfolio", "dividend", "rebalance", "dca", "net worth", "emergency fund",
        "inflation", "mortgage", "tax", "personal finance", "401k", "bond", "risk",
        "理财", "定投", "基金", "资产配置", "再平衡", "股息", "红利", "储蓄", "养老", "通胀", "国债", "仓位", "回撤",
    ),
    "finance": (
        "market", "markets", "stock", "stocks", "fed", "interest rate", "rates", "bank",
        "banking", "earnings", "valuation", "macro", "economy", "economic", "credit",
        "debt", "hedge fund", "private equity", "ipo", "m&a", "wall street", "treasury",
        "currency", "dollar", "china", "tariff", "bubble", "crash", "bull", "bear",
        "金融", "市场", "股市", "A股", "美股", "美联储", "利率", "降息", "财报", "估值", "宏观", "经济", "银行", "汇率", "债券", "黄金", "关税",
    ),
    "tech": (
        "ai", "llm", "gpt", "claude", "gemini", "model", "agent", "agents", "software",
        "code", "coding", "programming", "developer", "open source", "gpu", "nvidia",
        "chip", "semiconductor", "startup", "saas", "cloud", "product", "engineering",
        "robot", "openai", "anthropic", "deepseek", "transformer", "python", "rust",
        "科技", "人工智能", "大模型", "芯片", "半导体", "算力", "开源", "编程", "软件", "开发", "智能体", "机器人", "产品", "技术",
    ),
}

_TAG_RE = re.compile(r"<[^>]+>")
_SPACE_RE = re.compile(r"\s+")
_CJK_RE = re.compile(r"[\u4e00-\u9fff]")
_TWEET_URL_RE = re.compile(r"https?://(?:www\.)?(?:x|twitter)\.com/([A-Za-z0-9_]+)/status/(\d+)")
_STRIP_QUERY_KEYS = {"utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content", "ref", "s", "t"}


def strip_html(raw: str) -> str:
    if not raw:
        return ""
    text = html.unescape(raw)
    text = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", text, flags=re.IGNORECASE | re.DOTALL)
    text = re.sub(r"<br\s*/?>|</p>|</li>|</div>|</h[1-6]>", "\n", text, flags=re.IGNORECASE)
    text = _TAG_RE.sub(" ", text)
    lines = [_SPACE_RE.sub(" ", ln).strip() for ln in text.splitlines()]
    return "\n".join(ln for ln in lines if ln).strip()


def canonicalize_url(url: str) -> str:
    u = (url or "").strip()
    if not u:
        return ""
    parsed = urlparse(u)
    host = parsed.netloc.lower()
    if host.startswith("www."):
        host = host[4:]
    if host == "twitter.com":
        host = "x.com"
    query = [(k, v) for k, v in parse_qsl(parsed.query, keep_blank_values=False) if k.lower() not in _STRIP_QUERY_KEYS]
    path = parsed.path.rstrip("/") or "/"
    return urlunparse((parsed.scheme or "https", host, path, "", urlencode(query), ""))


def item_fingerprint(url: str, title: str) -> str:
    norm_title = re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "", (title or "").lower())[:80]
    key = canonicalize_url(url) or norm_title
    return hashlib.sha1(key.encode("utf-8")).hexdigest()[:16]


def detect_lang(text: str) -> str:
    if not text:
        return "en"
    cjk_count = len(_CJK_RE.findall(text))
    return "zh" if cjk_count >= max(4, len(text) * 0.08) else "en"


def parse_dt(raw: str | int | float | None, fallback: datetime | None = None) -> datetime:
    fb = fallback or datetime.now(UTC)
    if raw is None or raw == "":
        return fb
    if isinstance(raw, (int, float)):
        try:
            return datetime.fromtimestamp(float(raw), tz=UTC)
        except (OSError, ValueError, OverflowError):
            return fb
    s = str(raw).strip()
    try:
        dt = parsedate_to_datetime(s)
        return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)
    except (TypeError, ValueError):
        pass
    try:
        iso = s.replace("Z", "+00:00")
        dt = datetime.fromisoformat(iso)
        return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)
    except ValueError:
        return fb


def classify_category(title: str, body: str, source_default: str) -> tuple[str, list[str]]:
    text_low = f"{title} {title} {body[:1200]}".lower()
    scores: dict[str, float] = {cat: 0.0 for cat in CATEGORY_KEYWORDS}
    if source_default in scores:
        scores[source_default] += 2.6
    matched_tags: list[tuple[float, str]] = []
    for cat, kws in CATEGORY_KEYWORDS.items():
        for kw in kws:
            if kw in text_low:
                w = 1.6 if kw in title.lower() else 1.0
                scores[cat] += w
                matched_tags.append((w, kw))
    best_cat = max(scores, key=lambda c: scores[c])
    seen: set[str] = set()
    tags: list[str] = []
    for _, kw in sorted(matched_tags, key=lambda x: -x[0]):
        if kw not in seen and len(kw) <= 18:
            seen.add(kw)
            tags.append(kw)
        if len(tags) >= 4:
            break
    if not tags:
        cat_label_map = {
            "growth": "认知成长",
            "wealth": "财富思维",
            "personal_finance": "理财配置",
            "finance": "金融市场",
            "tech": "科技AI",
        }
        tags = [cat_label_map.get(best_cat, "精选")]
    return best_cat, tags


def estimate_read_minutes(text: str, lang: str) -> int:
    if not text:
        return 1
    if lang == "zh":
        chars = len(_CJK_RE.findall(text))
        return max(1, min(30, math.ceil(max(chars, len(text) * 0.5) / 380)))
    words = len(text.split())
    return max(1, min(30, math.ceil(words / 220)))


def extract_takeaways(title: str, body: str, lang: str) -> list[str]:
    cleaned = [ln.strip(" -•*·") for ln in body.splitlines() if len(ln.strip()) >= 18]
    if not cleaned:
        return [title[:120]] if title else []
    sentences: list[str] = []
    sep = r"[。！？；\n]+" if lang == "zh" else r"(?<=[.!?])\s+|\n+"
    for chunk in cleaned[:10]:
        for s in re.split(sep, chunk):
            s = s.strip()
            if len(s) >= (14 if lang == "zh" else 35):
                sentences.append(s[:160] + ("…" if len(s) > 160 else ""))
            if len(sentences) >= 3:
                return sentences
    return sentences[:3] if sentences else [cleaned[0][:160]]


def compute_quality_score(
    *,
    source_weight: float,
    body_len: int,
    published_at: datetime,
    now: datetime,
    engagement: dict[str, int] | None = None,
    source_kind: str = "author_essay",
) -> int:
    # 1. Source authority (0-35)
    score = 35.0 * max(0.4, min(1.0, source_weight))
    # 2. Content depth (0-25)
    if source_kind == "x_post":
        depth = min(1.0, body_len / 500.0)
    else:
        depth = min(1.0, body_len / 1400.0)
    score += 25.0 * (0.25 + 0.75 * depth)
    # 3. Engagement signal (0-20)
    eng = engagement or {}
    likes = max(0, int(eng.get("likes") or 0))
    rts = max(0, int(eng.get("retweets") or 0))
    points = max(0, int(eng.get("points") or 0))
    if likes or rts:
        eng_norm = min(1.0, math.log1p(likes + rts * 2.5) / math.log1p(3000))
        score += 20.0 * eng_norm
    elif points:
        eng_norm = min(1.0, math.log1p(points) / math.log1p(1000))
        score += 20.0 * eng_norm
    else:
        # Essays without public like counts receive a neutral baseline
        score += 10.0 if source_kind == "author_essay" else 7.0
    # 4. Recency (0-20)
    age_days = max(0.0, (now - published_at).total_seconds() / 86400.0)
    recency = math.exp(-age_days / 21.0)
    score += 20.0 * recency
    return max(10, min(99, round(score)))


def _parse_rss_or_atom(xml_text: str) -> list[dict[str, Any]]:
    xml_clean = re.sub(r"^\s*<\?xml[^>]*\?>", "", xml_text.strip(), count=1)
    # Recover from stray control characters
    xml_clean = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", xml_clean)
    root = ET.fromstring(xml_clean)
    items: list[dict[str, Any]] = []

    def local(tag: str) -> str:
        return tag.split("}", 1)[-1] if "}" in tag else tag

    tag_name = local(root.tag).lower()
    if tag_name == "rss" or root.findall(".//item"):
        for node in root.findall(".//item"):
            title = ""
            link = ""
            desc = ""
            content = ""
            pub = ""
            for ch in node:
                ln = local(ch.tag).lower()
                if ln == "title":
                    title = (ch.text or "").strip()
                elif ln == "link":
                    link = (ch.text or "").strip()
                elif ln == "description":
                    desc = ch.text or ""
                elif ln == "encoded":
                    content = ch.text or ""
                elif ln in {"pubdate", "date"}:
                    pub = (ch.text or "").strip()
            items.append({"title": title, "url": link, "body": content or desc, "published_raw": pub})
    else:
        for node in root:
            if local(node.tag).lower() != "entry":
                continue
            title = ""
            link = ""
            summary = ""
            content = ""
            pub = ""
            for ch in node:
                ln = local(ch.tag).lower()
                if ln == "title":
                    title = (ch.text or "").strip()
                elif ln == "link":
                    href = ch.attrib.get("href", "")
                    rel = ch.attrib.get("rel", "alternate")
                    if href and (not link or rel == "alternate"):
                        link = href.strip()
                    elif not link and ch.text:
                        link = ch.text.strip()
                elif ln == "summary":
                    summary = ch.text or ""
                elif ln == "content":
                    content = ch.text or ""
                elif ln in {"published", "updated"} and not pub:
                    pub = (ch.text or "").strip()
            items.append({"title": title, "url": link, "body": content or summary, "published_raw": pub})
    return items


def parse_fxtwitter_tweet(payload: dict[str, Any]) -> dict[str, Any] | None:
    tw = payload.get("tweet")
    if not isinstance(tw, dict):
        return None
    author = tw.get("author") or {}
    text = str(tw.get("text") or "").strip()
    if not text and isinstance(tw.get("article"), dict):
        art = tw["article"]
        text = f"{art.get('title', '')}\n{art.get('preview_text', '')}".strip()
    return {
        "text": text,
        "author_name": author.get("name") or author.get("screen_name") or "",
        "handle": author.get("screen_name") or "",
        "url": str(tw.get("url") or ""),
        "likes": int(tw.get("likes") or 0),
        "retweets": int(tw.get("retweets") or 0),
        "replies": int(tw.get("replies") or 0),
        "created_at": tw.get("created_at") or "",
    }


def _http_get(client: httpx.Client, url: str, *, headers: dict[str, str] | None = None, retries: int = 2) -> httpx.Response:
    last_err: Exception | None = None
    for attempt in range(retries + 1):
        try:
            r = client.get(url, headers=headers)
            r.raise_for_status()
            return r
        except Exception as exc:  # noqa: BLE001
            last_err = exc
            if attempt >= retries:
                break
    assert last_err is not None
    raise last_err


def fetch_x_via_twitterapi_io(client: httpx.Client, api_key: str, handles: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], dict[str, str]]:
    out: list[dict[str, Any]] = []
    errs: dict[str, str] = {}
    for h in handles:
        handle = h["handle"]
        try:
            r = _http_get(
                client,
                f"https://api.twitterapi.io/twitter/user/last_tweets?userName={handle}",
                headers={"X-API-Key": api_key},
                retries=1,
            )
            tweets = ((r.json().get("data") or {}).get("tweets")) or []
            for tw in tweets[:8]:
                if tw.get("isReply") or tw.get("retweeted_tweet"):
                    continue
                text = str(tw.get("text") or "").strip()
                if len(text) < 55:
                    continue
                tid = str(tw.get("id") or "")
                url = f"https://x.com/{handle}/status/{tid}" if tid else f"https://x.com/{handle}"
                out.append({
                    "title": text.splitlines()[0][:95],
                    "body": text,
                    "url": url,
                    "author": h["name"],
                    "source_name": f"X · @{handle}",
                    "source_id": f"x_{handle}",
                    "source_kind": "x_post",
                    "category_hint": h["category"],
                    "weight": float(h.get("weight", 0.9)),
                    "published_raw": tw.get("createdAt") or "",
                    "engagement": {
                        "likes": int(tw.get("likeCount") or 0),
                        "retweets": int(tw.get("retweetCount") or 0),
                        "replies": int(tw.get("replyCount") or 0),
                    },
                })
        except Exception as exc:  # noqa: BLE001
            errs[f"x_{handle}"] = type(exc).__name__
    return out, errs


def fetch_x_via_official_api(client: httpx.Client, bearer: str, handles: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], dict[str, str]]:
    out: list[dict[str, Any]] = []
    errs: dict[str, str] = {}
    auth = {"Authorization": f"Bearer {bearer}"}
    for h in handles:
        handle = h["handle"]
        try:
            u_resp = _http_get(client, f"https://api.x.com/2/users/by/username/{handle}", headers=auth, retries=1)
            uid = (u_resp.json().get("data") or {}).get("id")
            if not uid:
                continue
            t_resp = _http_get(
                client,
                f"https://api.x.com/2/users/{uid}/tweets?max_results=10&exclude=retweets,replies&tweet.fields=created_at,public_metrics",
                headers=auth,
                retries=1,
            )
            for tw in (t_resp.json().get("data") or []):
                text = str(tw.get("text") or "").strip()
                if len(text) < 55:
                    continue
                pm = tw.get("public_metrics") or {}
                out.append({
                    "title": text.splitlines()[0][:95],
                    "body": text,
                    "url": f"https://x.com/{handle}/status/{tw.get('id')}",
                    "author": h["name"],
                    "source_name": f"X · @{handle}",
                    "source_id": f"x_{handle}",
                    "source_kind": "x_post",
                    "category_hint": h["category"],
                    "weight": float(h.get("weight", 0.9)),
                    "published_raw": tw.get("created_at") or "",
                    "engagement": {
                        "likes": int(pm.get("like_count") or 0),
                        "retweets": int(pm.get("retweet_count") or 0),
                        "replies": int(pm.get("reply_count") or 0),
                    },
                })
        except Exception as exc:  # noqa: BLE001
            errs[f"x_{handle}"] = type(exc).__name__
    return out, errs


def fetch_x_via_rsshub(
    client: httpx.Client,
    bases: list[str],
    handles: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], dict[str, str], int]:
    out: list[dict[str, Any]] = []
    errs: dict[str, str] = {}
    candidates_for_fx: list[dict[str, Any]] = []
    for h in handles:
        handle = h["handle"]
        fetched_items: list[dict[str, Any]] | None = None
        last_err = "no_instance"
        for base in bases:
            try:
                url = f"{base.rstrip('/')}/twitter/user/{handle}"
                r = _http_get(client, url, retries=1)
                fetched_items = _parse_rss_or_atom(r.text)
                break
            except Exception as exc:  # noqa: BLE001
                last_err = type(exc).__name__
        if fetched_items is None:
            errs[f"x_{handle}"] = last_err
            continue
        kept = 0
        for it in fetched_items:
            raw_title = strip_html(it["title"])
            body = strip_html(it["body"]) or raw_title
            if raw_title.startswith("RT ") or raw_title.startswith("Re "):
                continue
            if len(body) < 45:
                continue
            rec = {
                "title": (raw_title or body.splitlines()[0])[:95],
                "body": body[:2000],
                "url": it["url"],
                "author": h["name"],
                "source_name": f"X · @{handle}",
                "source_id": f"x_{handle}",
                "source_kind": "x_post",
                "category_hint": h["category"],
                "weight": float(h.get("weight", 0.9)),
                "published_raw": it["published_raw"],
                "engagement": {},
            }
            out.append(rec)
            candidates_for_fx.append(rec)
            kept += 1
            if kept >= 4:
                break

    # Bounded enrichment via api.fxtwitter.com for real likes/retweets & clean text
    fx_ok = 0
    for rec in candidates_for_fx[:MAX_FX_ENRICH]:
        m = _TWEET_URL_RE.match(rec["url"])
        if not m:
            continue
        handle, tid = m.group(1), m.group(2)
        try:
            r = client.get(f"https://api.fxtwitter.com/{handle}/status/{tid}", timeout=8.0)
            if r.status_code != 200:
                continue
            parsed = parse_fxtwitter_tweet(r.json())
            if not parsed:
                continue
            if parsed["text"]:
                rec["body"] = parsed["text"][:2400]
                rec["title"] = parsed["text"].splitlines()[0][:95]
            rec["engagement"] = {
                "likes": parsed["likes"],
                "retweets": parsed["retweets"],
                "replies": parsed["replies"],
            }
            if parsed["created_at"]:
                rec["published_raw"] = parsed["created_at"]
            fx_ok += 1
        except Exception:  # noqa: BLE001
            continue
    return out, errs, fx_ok


def fetch_rss_sources(client: httpx.Client, feeds: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]]]:
    out: list[dict[str, Any]] = []
    health: dict[str, dict[str, Any]] = {}
    for feed in feeds:
        fid = feed["id"]
        try:
            r = _http_get(client, feed["url"], retries=2)
            rows = _parse_rss_or_atom(r.text)
            kept = 0
            for it in rows[: int(feed.get("max_items", 10))]:
                title = strip_html(it["title"])
                body = strip_html(it["body"])
                if not title or not it["url"]:
                    continue
                out.append({
                    "title": title[:140],
                    "body": body[:2400] if body else title,
                    "url": it["url"],
                    "author": feed["name"],
                    "source_name": feed["name"],
                    "source_id": fid,
                    "source_kind": "author_essay",
                    "category_hint": feed["category"],
                    "weight": float(feed.get("weight", 0.9)),
                    "published_raw": it["published_raw"],
                    "engagement": {},
                })
                kept += 1
            health[fid] = {"name": feed["name"], "kind": "author_essay", "status": "ok", "count": kept}
        except Exception as exc:  # noqa: BLE001
            health[fid] = {"name": feed["name"], "kind": "author_essay", "status": "error", "count": 0, "error": type(exc).__name__}
    return out, health


def fetch_community_sources(client: httpx.Client, cfg: dict[str, Any]) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]]]:
    out: list[dict[str, Any]] = []
    health: dict[str, dict[str, Any]] = {}

    if cfg.get("hn_enabled", True):
        min_pts = int(cfg.get("hn_min_points", 200))
        limit = int(cfg.get("hn_max_items", 20))
        try:
            r = _http_get(
                client,
                f"https://hn.algolia.com/api/v1/search?tags=story&numericFilters=points>{min_pts}&hitsPerPage={limit}",
                retries=2,
            )
            hits = r.json().get("hits") or []
            kept = 0
            for h in hits:
                title = (h.get("title") or "").strip()
                url = h.get("url") or f"https://news.ycombinator.com/item?id={h.get('objectID')}"
                if not title:
                    continue
                pts = int(h.get("points") or 0)
                comments = int(h.get("num_comments") or 0)
                out.append({
                    "title": title[:140],
                    "body": strip_html(h.get("story_text") or "") or f"Hacker News 热门讨论：{pts} 赞 · {comments} 评论。",
                    "url": url,
                    "author": h.get("author") or "HN",
                    "source_name": "Hacker News",
                    "source_id": "hacker_news",
                    "source_kind": "community",
                    "category_hint": "tech",
                    "weight": 0.85,
                    "published_raw": h.get("created_at") or "",
                    "engagement": {"points": pts, "replies": comments},
                })
                kept += 1
            health["hacker_news"] = {"name": "Hacker News", "kind": "community", "status": "ok", "count": kept}
        except Exception as exc:  # noqa: BLE001
            health["hacker_news"] = {"name": "Hacker News", "kind": "community", "status": "error", "count": 0, "error": type(exc).__name__}

    if cfg.get("wscn_enabled", True):
        limit = int(cfg.get("wscn_max_items", 15))
        try:
            r = _http_get(
                client,
                f"https://api-one-wscn.awtmt.com/apiv1/content/information-flow?channel=global-channel&limit={limit}",
                retries=2,
            )
            raw_items = ((r.json().get("data") or {}).get("items")) or []
            kept = 0
            for entry in raw_items:
                res = entry.get("resource") or {}
                title = strip_html(res.get("title") or "")
                uri = res.get("uri") or ""
                summary = strip_html(res.get("content_short") or res.get("content") or "")
                if not title or not uri or len(summary) < 12:
                    continue
                author_info = res.get("author") or {}
                out.append({
                    "title": title[:140],
                    "body": summary[:1200],
                    "url": uri,
                    "author": author_info.get("display_name") or "华尔街见闻",
                    "source_name": "华尔街见闻",
                    "source_id": "wallstreetcn",
                    "source_kind": "community",
                    "category_hint": "finance",
                    "weight": 0.84,
                    "published_raw": res.get("display_time") or "",
                    "engagement": {},
                })
                kept += 1
            health["wallstreetcn"] = {"name": "华尔街见闻", "kind": "community", "status": "ok", "count": kept}
        except Exception as exc:  # noqa: BLE001
            health["wallstreetcn"] = {"name": "华尔街见闻", "kind": "community", "status": "error", "count": 0, "error": type(exc).__name__}

    return out, health


def _optional_llm_enrich(client: httpx.Client, new_items: list[dict[str, Any]]) -> int:
    """Optional Chinese title + 3-point takeaway enrichment if GEMINI_API_KEY / OPENAI_API_KEY is configured."""
    gemini_key = os.getenv("GEMINI_API_KEY", "").strip()
    openai_key = os.getenv("OPENAI_API_KEY", "").strip()
    if not gemini_key and not openai_key:
        return 0
    targets = [it for it in sorted(new_items, key=lambda x: -x["quality_score"]) if it["lang"] == "en"][:15]
    if not targets:
        return 0
    enriched = 0
    for it in targets:
        prompt = (
            "请把下面英文内容提炼成简洁中文JSON，字段为 {\"title_zh\": \"中文标题\", \"takeaways_zh\": [\"要点1\", \"要点2\", \"要点3\"]}。\n"
            f"Title: {it['title']}\nBody: {it['summary'][:900]}"
        )
        try:
            text_out = ""
            if gemini_key:
                r = client.post(
                    f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent?key={gemini_key}",
                    json={"contents": [{"parts": [{"text": prompt}]}]},
                    timeout=18.0,
                )
                if r.status_code == 200:
                    cands = r.json().get("candidates") or []
                    if cands:
                        parts = (cands[0].get("content") or {}).get("parts") or []
                        text_out = "".join(p.get("text", "") for p in parts)
            elif openai_key:
                r = client.post(
                    "https://api.openai.com/v1/chat/completions",
                    headers={"Authorization": f"Bearer {openai_key}"},
                    json={"model": "gpt-4o-mini", "messages": [{"role": "user", "content": prompt}], "temperature": 0.2},
                    timeout=18.0,
                )
                if r.status_code == 200:
                    choices = r.json().get("choices") or []
                    if choices:
                        text_out = (choices[0].get("message") or {}).get("content") or ""
            m = re.search(r"\{.*\}", text_out, flags=re.DOTALL)
            if not m:
                continue
            parsed = json.loads(m.group(0))
            if parsed.get("title_zh"):
                it["title_zh"] = str(parsed["title_zh"]).strip()[:120]
            if isinstance(parsed.get("takeaways_zh"), list) and parsed["takeaways_zh"]:
                it["takeaways"] = [str(x).strip()[:160] for x in parsed["takeaways_zh"][:3] if str(x).strip()]
            enriched += 1
        except Exception:  # noqa: BLE001
            continue
    return enriched


_GTRANS_URL = "https://translate.googleapis.com/translate_a/single"
_TRANS_SEP = "\n|||9911|||\n"
_TRANS_SEP_RE = re.compile(r"\s*\|\|\|\s*9911\s*\|\|\|\s*")


def _needs_zh_translation(text: str) -> bool:
    s = (text or "").strip()
    if len(s) < 3:
        return False
    return detect_lang(s) == "en"


def translate_text_zh(client: httpx.Client, text: str, max_chunk: int = 1200) -> str:
    """Zero-key Chinese translation via Google Translate gtx endpoint. Gracefully returns '' on failure."""
    raw = (text or "").strip()
    if not raw:
        return ""
    chunks: list[str] = []
    cur = raw
    while len(cur) > max_chunk:
        split_at = max(cur.rfind("\n", 0, max_chunk), cur.rfind(". ", 0, max_chunk), cur.rfind(" ", 0, max_chunk))
        if split_at < max_chunk // 3:
            split_at = max_chunk
        chunks.append(cur[:split_at].strip())
        cur = cur[split_at:].strip()
    if cur:
        chunks.append(cur)

    translated_parts: list[str] = []
    for ch in chunks:
        if not ch:
            continue
        url = f"{_GTRANS_URL}?client=gtx&sl=auto&tl=zh-CN&dt=t&q={quote(ch)}"
        ok = False
        for attempt in range(2):
            try:
                r = client.get(url, timeout=12.0)
                if r.status_code == 200:
                    data = r.json()
                    if isinstance(data, list) and data and isinstance(data[0], list):
                        seg = "".join(str(part[0]) for part in data[0] if part and part[0])
                        if seg.strip():
                            translated_parts.append(seg.strip())
                            ok = True
                            break
                elif r.status_code == 429:
                    time.sleep(0.8 * (attempt + 1))
            except Exception:  # noqa: BLE001
                time.sleep(0.3)
        if not ok:
            return ""
    return "\n".join(translated_parts).strip()


def _translate_one_item(it: dict[str, Any], client: httpx.Client) -> bool:
    title = str(it.get("title") or "").strip()
    summary = str(it.get("summary") or "").strip()
    takeaways = [str(x).strip() for x in (it.get("takeaways") or [])[:3] if str(x).strip()]
    excerpt = str(it.get("body_excerpt") or "").strip()[:950]

    parts = [title, summary, *takeaways]
    packed = _TRANS_SEP.join(parts)
    out_packed = translate_text_zh(client, packed)
    if out_packed:
        segs = [s.strip() for s in _TRANS_SEP_RE.split(out_packed)]
        if segs and segs[0] and not it.get("title_zh"):
            it["title_zh"] = segs[0][:160]
        if len(segs) >= 2 and segs[1] and not it.get("summary_zh"):
            it["summary_zh"] = segs[1][:600]
        if len(segs) > 2 and takeaways:
            tk_zh = [x[:200] for x in segs[2 : 2 + len(takeaways)] if x]
            if tk_zh:
                it["takeaways_zh"] = tk_zh

    if it.get("summary_zh") and not it.get("body_excerpt_zh"):
        it["body_excerpt_zh"] = it["summary_zh"]
        if len(excerpt) > len(summary) + 180:
            extra_tail = excerpt[len(summary) : len(summary) + 600].strip()
            if extra_tail:
                tail_zh = translate_text_zh(client, extra_tail)
                if tail_zh:
                    it["body_excerpt_zh"] = f"{it['summary_zh']}\n{tail_zh}"[:1800]

    return bool(it.get("title_zh") or it.get("summary_zh"))


def translate_english_items(
    client: httpx.Client,
    items: list[dict[str, Any]],
    *,
    max_per_run: int = 200,
    max_workers: int = 6,
    time_budget_seconds: float = 180.0,
) -> int:
    """Concurrently translate English items lacking cached Chinese fields with a hard time budget."""
    targets = [
        it for it in items
        if (it.get("lang") == "en" or _needs_zh_translation(it.get("title", "")))
        and not (it.get("title_zh") and it.get("summary_zh"))
    ][:max_per_run]
    if not targets:
        return 0

    t_start = time.monotonic()
    translated = 0
    if max_workers <= 1 or len(targets) <= 2:
        for it in targets:
            if time.monotonic() - t_start > time_budget_seconds:
                break
            if _translate_one_item(it, client):
                translated += 1
        return translated

    # Use a shared thread-safe client pool per worker
    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        futs = []
        for it in targets:
            futs.append(pool.submit(_translate_one_item, it, client))
        done_cnt = 0
        for fut in as_completed(futs):
            done_cnt += 1
            try:
                if fut.result():
                    translated += 1
            except Exception:  # noqa: BLE001
                pass
            if done_cnt % 25 == 0:
                print(f"[TRANSLATE] {done_cnt}/{len(targets)} done ({translated} ok, {time.monotonic() - t_start:.1f}s)", flush=True)
            if time.monotonic() - t_start > time_budget_seconds:
                print(f"[TRANSLATE] Time budget reached ({time_budget_seconds:.0f}s); remaining items will finish next run.", flush=True)
                for rem in futs:
                    rem.cancel()
                break
    return translated


def normalize_and_merge(
    raw_records: list[dict[str, Any]],
    existing_items: list[dict[str, Any]],
    *,
    now: datetime,
) -> tuple[list[dict[str, Any]], int]:
    cutoff = now - timedelta(days=RETENTION_DAYS)
    by_id: dict[str, dict[str, Any]] = {}
    for old in existing_items:
        if old.get("id"):
            by_id[old["id"]] = dict(old)

    new_count = 0
    seen_titles: set[str] = {re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "", (x.get("title") or "").lower())[:60] for x in by_id.values()}
    today_str = now.astimezone(BEIJING_TZ).strftime("%Y-%m-%d")

    for rec in raw_records:
        url = canonicalize_url(rec.get("url") or "")
        title = _SPACE_RE.sub(" ", str(rec.get("title") or "")).strip()
        if not title or not url:
            continue
        fid = item_fingerprint(url, title)
        tkey = re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "", title.lower())[:60]
        if fid in by_id:
            # Update engagement metrics if freshly enriched while preserving cached Chinese translations
            new_eng = rec.get("engagement") or {}
            if any(new_eng.values()):
                by_id[fid]["engagement"] = new_eng
            continue
        if tkey and tkey in seen_titles:
            continue

        body = str(rec.get("body") or title).strip()
        pub_dt = parse_dt(rec.get("published_raw"), fallback=now)
        if pub_dt > now + timedelta(days=1):
            pub_dt = now
        lang = detect_lang(f"{title} {body[:300]}")
        cat, tags = classify_category(title, body, rec.get("category_hint", "tech"))
        q_score = compute_quality_score(
            source_weight=float(rec.get("weight", 0.85)),
            body_len=len(body),
            published_at=pub_dt,
            now=now,
            engagement=rec.get("engagement"),
            source_kind=rec.get("source_kind", "author_essay"),
        )
        summary = body[:480] + ("…" if len(body) > 480 else "")
        item = {
            "id": fid,
            "title": title,
            "summary": summary,
            "body_excerpt": body[:1600],
            "url": url,
            "author": rec.get("author") or rec.get("source_name") or "",
            "source_name": rec.get("source_name") or "",
            "source_id": rec.get("source_id") or "",
            "source_kind": rec.get("source_kind") or "author_essay",
            "category": cat,
            "tags": tags,
            "lang": lang,
            "published_at": pub_dt.isoformat(),
            "published_date": pub_dt.astimezone(BEIJING_TZ).strftime("%Y-%m-%d"),
            "ingested_date": today_str,
            "read_minutes": estimate_read_minutes(body, lang),
            "quality_score": q_score,
            "engagement": rec.get("engagement") or {},
            "takeaways": extract_takeaways(title, body, lang),
        }
        by_id[fid] = item
        seen_titles.add(tkey)
        new_count += 1

    # Keep items within retention window, or high-signal timeless classics if pool is still small
    kept = [
        it for it in by_id.values()
        if parse_dt(it.get("published_at"), fallback=now) >= cutoff or it.get("quality_score", 0) >= 72
    ]
    kept.sort(key=lambda x: (x.get("published_at", ""), x.get("quality_score", 0)), reverse=True)
    return kept[:MAX_ITEMS], new_count


def pick_today_top5(items: list[dict[str, Any]]) -> list[str]:
    """Select 5 balanced top-quality recent picks across the 5 categories."""
    pool = sorted(items[:120], key=lambda x: (x.get("quality_score", 0), x.get("published_at", "")), reverse=True)
    chosen: list[str] = []
    used_cats: set[str] = set()
    for it in pool:
        if it["category"] not in used_cats:
            chosen.append(it["id"])
            used_cats.add(it["category"])
        if len(chosen) >= 5:
            return chosen
    for it in pool:
        if it["id"] not in chosen:
            chosen.append(it["id"])
        if len(chosen) >= 5:
            break
    return chosen


def write_snapshot_atomic(snapshot: dict[str, Any], target_path: Path = OUTPUT_PATH) -> None:
    target_path.parent.mkdir(parents=True, exist_ok=True)
    new_count = len(snapshot.get("items") or [])
    if new_count == 0:
        raise RuntimeError("Refusing to write empty digest snapshot")
    if target_path.exists():
        try:
            old = json.loads(target_path.read_text(encoding="utf-8"))
            old_count = len(old.get("items") or [])
            if old_count >= 10 and new_count < old_count * 0.5:
                raise RuntimeError(f"Refusing to shrink digest snapshot from {old_count} to {new_count}")
        except json.JSONDecodeError:
            pass
    tmp = target_path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(snapshot, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    tmp.replace(target_path)


def build_digest() -> dict[str, Any]:
    cfg = json.loads(SOURCES_PATH.read_text(encoding="utf-8"))
    now = datetime.now(UTC)
    now_bj = now.astimezone(BEIJING_TZ)

    existing_items: list[dict[str, Any]] = []
    if OUTPUT_PATH.exists():
        try:
            existing_items = json.loads(OUTPUT_PATH.read_text(encoding="utf-8")).get("items") or []
        except json.JSONDecodeError:
            existing_items = []

    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0.0.0 Safari/537.36",
        "Accept": "application/rss+xml, application/atom+xml, application/xml, application/json, text/xml;q=0.9, */*;q=0.8",
    }

    raw_records: list[dict[str, Any]] = []
    source_health: dict[str, dict[str, Any]] = {}

    with httpx.Client(timeout=18.0, headers=headers, follow_redirects=True) as client:
        # 1. X native posts (pluggable priority)
        twitterapi_key = os.getenv("TWITTERAPI_IO_KEY", "").strip()
        x_bearer = os.getenv("X_BEARER_TOKEN", "").strip()
        custom_rsshub = os.getenv("RSSHUB_BASE_URL", "").strip()
        x_handles = cfg.get("x_handles") or []

        if twitterapi_key:
            x_engine = "twitterapi_io"
            x_rows, x_errs = fetch_x_via_twitterapi_io(client, twitterapi_key, x_handles)
            fx_ok = 0
        elif x_bearer:
            x_engine = "x_official_api"
            x_rows, x_errs = fetch_x_via_official_api(client, x_bearer, x_handles)
            fx_ok = 0
        else:
            x_engine = "rsshub_custom" if custom_rsshub else "rsshub_community"
            bases = [custom_rsshub] if custom_rsshub else list(cfg.get("default_rsshub_instances") or [])
            x_rows, x_errs, fx_ok = fetch_x_via_rsshub(client, bases, x_handles)

        raw_records.extend(x_rows)
        source_health["x_native"] = {
            "name": f"X 原帖 ({x_engine})",
            "kind": "x_post",
            "status": "ok" if x_rows else ("error" if x_errs else "empty"),
            "count": len(x_rows),
            "failed_handles": len(x_errs),
            "fx_enriched": fx_ok,
        }

        # 2. Author essay RSS/Atom feeds
        rss_rows, rss_health = fetch_rss_sources(client, cfg.get("rss_feeds") or [])
        raw_records.extend(rss_rows)
        source_health.update(rss_health)

        # 3. Community highlights
        comm_rows, comm_health = fetch_community_sources(client, cfg.get("community_apis") or {})
        raw_records.extend(comm_rows)
        source_health.update(comm_health)

        # 4. Merge & deduplicate
        items, new_count = normalize_and_merge(raw_records, existing_items, now=now)

        # 5. Optional LLM Chinese summaries for newly added English items
        today_str = now_bj.strftime("%Y-%m-%d")
        new_today_items = [it for it in items if it.get("ingested_date") == today_str]
        llm_enriched = _optional_llm_enrich(client, new_today_items)

        # 6. Free automatic Chinese translation for any English item lacking cached translations
        translated_count = translate_english_items(client, items, max_per_run=200)

    # Stats
    by_cat = Counter(it["category"] for it in items)
    by_kind = Counter(it["source_kind"] for it in items)
    daily_counts = Counter(it["published_date"] for it in items)
    daily_14d = []
    for offset in range(13, -1, -1):
        day = (now_bj.date() - timedelta(days=offset)).isoformat()
        daily_14d.append({"date": day, "count": int(daily_counts.get(day, 0))})

    today_picks = pick_today_top5(items)

    return {
        "meta": {
            "generated_at": now_bj.isoformat(),
            "latest_date": max((it["published_date"] for it in items), default=today_str),
            "x_engine": x_engine,
            "llm_enriched": llm_enriched,
            "translated_count": translated_count,
            "new_this_run": new_count,
            "version": "x-digest-v2",
        },
        "categories": cfg["categories"],
        "stats": {
            "total_items": len(items),
            "new_today": len(new_today_items),
            "x_post_count": int(by_kind.get("x_post", 0)),
            "essay_count": int(by_kind.get("author_essay", 0)),
            "community_count": int(by_kind.get("community", 0)),
            "by_category": {c["id"]: int(by_cat.get(c["id"], 0)) for c in cfg["categories"]},
            "daily_14d": daily_14d,
            "source_health": source_health,
            "today_picks": today_picks,
        },
        "items": items,
    }


def main() -> int:
    snapshot = build_digest()
    write_snapshot_atomic(snapshot, OUTPUT_PATH)
    st = snapshot["stats"]
    kb = OUTPUT_PATH.stat().st_size / 1024.0
    print(f"[OK] Wrote {OUTPUT_PATH} ({kb:.1f} KB) total={st['total_items']} new={snapshot['meta']['new_this_run']}")
    print(f"[KINDS] x_post={st['x_post_count']} essay={st['essay_count']} community={st['community_count']} x_engine={snapshot['meta']['x_engine']}")
    print(f"[CATS] {st['by_category']}")
    ok_src = sum(1 for v in st["source_health"].values() if v["status"] == "ok")
    print(f"[SOURCES] {ok_src}/{len(st['source_health'])} ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
