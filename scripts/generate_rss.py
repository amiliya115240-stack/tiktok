from __future__ import annotations

from datetime import datetime, timezone
from email.utils import format_datetime
import html
import json
import os
from pathlib import Path
import re
import sys
import xml.etree.ElementTree as ET

from apify_client import ApifyClient

ROOT_DIR = Path(__file__).resolve().parent.parent
CONFIG_PATH = ROOT_DIR / "config.json"
CACHE_PATH = ROOT_DIR / "data" / "items.json"
RSS_PATH = ROOT_DIR / "docs" / "rss.xml"

ACTOR_ID = "clockworks/tiktok-scraper"
CONTROL_CHARS_RE = re.compile(r"[\x00-\x08\x0B\x0C\x0E-\x1F\x7F]")


def clean_xml_text(value: str | None) -> str:
    """Remove invalid XML 1.0 control characters and trim whitespace."""
    if not value:
        return ""
    return CONTROL_CHARS_RE.sub("", str(value)).strip()


def parse_timestamp(item: dict) -> datetime:
    """Extract UTC datetime from Apify TikTok item fields."""
    iso_value = item.get("createTimeISO")
    if isinstance(iso_value, str) and iso_value.strip():
        try:
            normalized = iso_value.strip().replace("Z", "+00:00")
            dt = datetime.fromisoformat(normalized)
            return dt.astimezone(timezone.utc) if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
        except ValueError:
            pass

    unix_value = item.get("createTime")
    if isinstance(unix_value, (int, float)) and unix_value > 0:
        return datetime.fromtimestamp(unix_value, tz=timezone.utc)

    return datetime.now(timezone.utc)


def load_json(path: Path, default):
    """Load JSON file if present, otherwise return default."""
    if not path.exists():
        return default
    with path.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def normalize_item(raw: dict) -> dict | None:
    """Normalize a raw Apify dataset record into a stable RSS item dictionary."""
    author_meta = raw.get("authorMeta") or {}
    username = clean_xml_text(author_meta.get("name") or author_meta.get("author") or "")
    nickname = clean_xml_text(author_meta.get("nickName") or "")

    video_id = clean_xml_text(str(raw.get("id") or ""))
    url = clean_xml_text(raw.get("webVideoUrl") or raw.get("url") or "")
    if not url and username and video_id:
        url = f"https://www.tiktok.com/@{username}/video/{video_id}"

    if not url and not video_id:
        return None

    caption = clean_xml_text(raw.get("text") or raw.get("caption") or "")
    dt = parse_timestamp(raw)

    hashtags: list[str] = []
    for tag in raw.get("hashtags") or []:
        if isinstance(tag, dict) and tag.get("name"):
            cleaned = clean_xml_text(tag["name"]).lstrip("#")
            if cleaned:
                hashtags.append(f"#{cleaned}")
        elif isinstance(tag, str) and tag.strip():
            cleaned = clean_xml_text(tag).lstrip("#")
            if cleaned:
                hashtags.append(f"#{cleaned}")

    views = raw.get("playCount") or raw.get("views") or 0
    likes = raw.get("diggCount") or raw.get("hearts") or raw.get("likes") or 0
    comments = raw.get("commentCount") or 0
    shares = raw.get("shareCount") or 0

    if nickname and username:
        author_label = f"{nickname} (@{username})"
    elif username:
        author_label = f"@{username}"
    else:
        author_label = "TikTok User"

    title_preview = caption[:90] + ("..." if len(caption) > 90 else "")
    title = f"{author_label}: {title_preview}" if title_preview else f"TikTok post by {author_label}"

    return {
        "id": video_id or url,
        "url": url,
        "title": title,
        "author": author_label,
        "caption": caption,
        "hashtags": hashtags,
        "views": views,
        "likes": likes,
        "comments": comments,
        "shares": shares,
        "timestamp": dt.timestamp(),
        "pub_date_rfc2822": format_datetime(dt, usegmt=True),
    }


def fetch_tiktok_items(config: dict, token: str) -> list[dict]:
    """Run Apify clockworks/tiktok-scraper for configured hashtags and keywords."""
    hashtags = [str(t).lstrip("#").strip() for t in config.get("hashtags", []) if str(t).strip()]
    search_queries = [str(q).strip() for q in config.get("search_queries", []) if str(q).strip()]

    if not hashtags and not search_queries:
        raise ValueError("config.json must define at least one hashtag or search_queries item.")

    run_input: dict = {
        "resultsPerPage": int(config.get("results_per_page", 10)),
        "maxFollowersPerProfile": 0,
        "maxFollowingPerProfile": 0,
        "commentsPerPost": 0,
        "topLevelCommentsPerPost": 0,
        "maxRepliesPerComment": 0,
    }
    if hashtags:
        run_input["hashtags"] = hashtags
    if search_queries:
        run_input["searchQueries"] = search_queries
        run_input["searchSection"] = "/video"
    if config.get("proxy_country_code"):
        run_input["proxyCountryCode"] = config["proxy_country_code"]

    client = ApifyClient(token)
    run = client.actor(ACTOR_ID).call(run_input=run_input)
    dataset_id = run["defaultDatasetId"] if isinstance(run, dict) else run.default_dataset_id

    items: list[dict] = []
    for raw in client.dataset(dataset_id).iterate_items():
        entry = normalize_item(raw)
        if entry:
            items.append(entry)
    return items


def infer_feed_self_url(config: dict) -> str | None:
    """Return configured feed URL or infer GitHub Pages rss.xml URL when in CI."""
    if config.get("feed_self_url"):
        return clean_xml_text(config["feed_self_url"])

    repo_slug = os.environ.get("GITHUB_REPOSITORY", "").strip()
    if "/" not in repo_slug:
        return None
    owner, repo = repo_slug.split("/", 1)
    if repo.lower() == f"{owner.lower()}.github.io":
        return f"https://{owner}.github.io/rss.xml"
    return f"https://{owner}.github.io/{repo}/rss.xml"


def build_rss_xml(items: list[dict], config: dict, feed_self_url: str | None = None) -> ET.ElementTree:
    """Construct an RSS 2.0 XML ElementTree from normalized items."""
    ET.register_namespace("atom", "http://www.w3.org/2005/Atom")
    rss = ET.Element("rss", {"version": "2.0"})
    channel = ET.SubElement(rss, "channel")

    ET.SubElement(channel, "title").text = clean_xml_text(config.get("feed_title", "TikTok RSS Feed"))
    ET.SubElement(channel, "link").text = clean_xml_text(config.get("feed_link", "https://www.tiktok.com"))
    ET.SubElement(channel, "description").text = clean_xml_text(
        config.get("feed_description", "Public TikTok posts tracked via hashtags and keywords")
    )
    ET.SubElement(channel, "lastBuildDate").text = format_datetime(datetime.now(timezone.utc), usegmt=True)

    if feed_self_url:
        ET.SubElement(
            channel,
            "{http://www.w3.org/2005/Atom}link",
            {"href": feed_self_url, "rel": "self", "type": "application/rss+xml"},
        )

    for entry in items:
        item_el = ET.SubElement(channel, "item")
        ET.SubElement(item_el, "title").text = entry["title"]
        ET.SubElement(item_el, "link").text = entry["url"]

        guid_value = entry["url"] or entry["id"]
        is_permalink = "true" if guid_value.startswith("http") else "false"
        ET.SubElement(item_el, "guid", {"isPermaLink": is_permalink}).text = guid_value
        ET.SubElement(item_el, "pubDate").text = entry["pub_date_rfc2822"]

        tags_html = (
            f"<p><strong>Tags:</strong> {html.escape(' '.join(entry['hashtags']))}</p>"
            if entry.get("hashtags")
            else ""
        )
        desc_html = (
            f"<p><strong>Author:</strong> {html.escape(entry['author'])}</p>"
            f"<p>{html.escape(entry['caption'])}</p>"
            f"{tags_html}"
            f"<p>Views: {entry['views']} | Likes: {entry['likes']} | Comments: {entry['comments']} | Shares: {entry['shares']}</p>"
            f'<p><a href="{html.escape(entry["url"])}">Watch on TikTok</a></p>'
        )
        ET.SubElement(item_el, "description").text = desc_html

    tree = ET.ElementTree(rss)
    ET.indent(tree, space="  ")
    return tree


def main() -> int:
    token = os.environ.get("APIFY_TOKEN", "").strip()
    if not token:
        print("Error: APIFY_TOKEN environment variable is not set.", file=sys.stderr)
        return 1

    config = load_json(CONFIG_PATH, {})
    existing_items: list[dict] = load_json(CACHE_PATH, [])
    new_items = fetch_tiktok_items(config, token)

    merged: dict[str, dict] = {item["id"]: item for item in existing_items if item.get("id")}
    for item in new_items:
        merged[item["id"]] = item

    max_items = int(config.get("max_feed_items", 100))
    sorted_items = sorted(merged.values(), key=lambda x: x.get("timestamp", 0), reverse=True)[:max_items]

    CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    with CACHE_PATH.open("w", encoding="utf-8") as fh:
        json.dump(sorted_items, fh, ensure_ascii=False, indent=2)

    RSS_PATH.parent.mkdir(parents=True, exist_ok=True)
    feed_self_url = infer_feed_self_url(config)
    tree = build_rss_xml(sorted_items, config, feed_self_url=feed_self_url)
    tree.write(RSS_PATH, encoding="utf-8", xml_declaration=True)

    print(f"Fetched {len(new_items)} items; wrote {len(sorted_items)} items to {RSS_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
