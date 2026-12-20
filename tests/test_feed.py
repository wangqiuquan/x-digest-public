"""Unit tests for X & Thinkers reading digest pipeline."""

from __future__ import annotations

import json
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

APP_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = APP_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from update_feed import (
    _parse_rss_or_atom,
    canonicalize_url,
    classify_category,
    compute_quality_score,
    normalize_and_merge,
    parse_fxtwitter_tweet,
    write_snapshot_atomic,
)


def test_canonicalize_url_strips_tracking_and_normalizes_twitter() -> None:
    assert (
        canonicalize_url("https://twitter.com/naval/status/123?s=20&t=abc&utm_source=x")
        == "https://x.com/naval/status/123"
    )
    assert (
        canonicalize_url("https://www.fs.blog/mental-models/?utm_medium=rss")
        == "https://fs.blog/mental-models"
    )


def test_parse_rss_and_atom_feeds() -> None:
    rss = """<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0"><channel><item>
      <title>How to Get Rich</title>
      <link>https://nav.al/rich</link>
      <description><![CDATA[<p>Seek wealth, not money or status.</p>]]></description>
      <pubDate>Sun, 20 Dec 2026 08:00:00 GMT</pubDate>
    </item></channel></rss>"""
    rows = _parse_rss_or_atom(rss)
    assert len(rows) == 1 and rows[0]["title"] == "How to Get Rich"

    atom = """<?xml version="1.0" encoding="UTF-8"?>
    <feed xmlns="http://www.w3.org/2005/Atom"><entry>
      <title>AI Agents</title>
      <link rel="alternate" href="https://example.com/agents"/>
      <summary>Agents use tools reliably.</summary>
      <published>2026-12-20T08:00:00Z</published>
    </entry></feed>"""
    arows = _parse_rss_or_atom(atom)
    assert len(arows) == 1 and arows[0]["url"] == "https://example.com/agents"


def test_classification_and_quality_score_bounds() -> None:
    cat, tags = classify_category("How compounding creates wealth", "equity and leverage in startups", "growth")
    assert cat == "wealth"
    assert any(t in tags for t in ("wealth", "compounding", "equity"))

    cat_zh, _ = classify_category("ETF 定投再平衡与资产配置", "坚持长期储蓄和红利股息策略", "finance")
    assert cat_zh == "personal_finance"

    now = datetime(2026, 12, 20, tzinfo=UTC)
    s_high = compute_quality_score(
        source_weight=1.0, body_len=2000, published_at=now, now=now, engagement={"likes": 5000, "retweets": 800}, source_kind="x_post"
    )
    s_low = compute_quality_score(
        source_weight=0.5, body_len=50, published_at=now - timedelta(days=80), now=now, source_kind="community"
    )
    assert 10 <= s_low < s_high <= 99


def test_fxtwitter_parser_extracts_engagement() -> None:
    parsed = parse_fxtwitter_tweet({
        "tweet": {
            "url": "https://x.com/naval/status/1",
            "text": "Seek wealth, not money or status. Wealth is assets that earn while you sleep.",
            "likes": 1200,
            "retweets": 300,
            "replies": 45,
            "created_at": "Thu May 31 08:23:54 +0000 2018",
            "author": {"name": "Naval", "screen_name": "naval"},
        }
    })
    assert parsed is not None
    assert parsed["likes"] == 1200 and parsed["retweets"] == 300


def test_normalize_dedup_and_fail_closed_guard(tmp_path: Path) -> None:
    now = datetime(2026, 12, 20, tzinfo=UTC)
    raw = [
        {"title": "Compound Interest", "body": "Long explanation " * 20, "url": "https://x.com/a/status/1?s=20", "source_kind": "x_post", "category_hint": "wealth"},
        {"title": "Compound Interest", "body": "Duplicate", "url": "https://twitter.com/a/status/1", "source_kind": "x_post", "category_hint": "wealth"},
    ]
    merged, new_cnt = normalize_and_merge(raw, [], now=now)
    assert len(merged) == 1 and new_cnt == 1

    target = tmp_path / "digest.json"
    good = {"items": [{"id": str(i)} for i in range(20)]}
    write_snapshot_atomic(good, target)

    with pytest.raises(RuntimeError, match="empty"):
        write_snapshot_atomic({"items": []}, target)
    with pytest.raises(RuntimeError, match="shrink"):
        write_snapshot_atomic({"items": [{"id": "1"}]}, target)
    assert len(json.loads(target.read_text(encoding="utf-8"))["items"]) == 20
