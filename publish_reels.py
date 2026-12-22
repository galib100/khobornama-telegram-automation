#!/usr/bin/env python3
"""
Khobornama 6-Hourly Top 20 Reels Auto Publisher
Generates a 9:16 (1080x1920) fast-paced motion-graphics Reels video for the latest 20 news items
and publishes it to the Facebook Page as a Reel.
"""

import json
import logging
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

from demo_forc_card_gen.reels_generator import ReelsGenerator, fetch_articles_from_api

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO"),
    format="%(asctime)s %(levelname)s %(message)s",
)
log = logging.getLogger("khobornama-reels-publisher")

FB_PAGE_ID = os.environ.get("FACEBOOK_PAGE_ID", "").strip()
FB_ACCESS_TOKEN = os.environ.get("FACEBOOK_PAGE_ACCESS_TOKEN", "").strip()
FB_API_VERSION = os.getenv("FB_API_VERSION", "v21.0")

BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
TELEGRAM_REELS_ENABLED = os.getenv("TELEGRAM_REELS_ENABLED", "false").lower() == "true"

REELS_NEWS_COUNT = int(os.getenv("REELS_NEWS_COUNT", "20"))
REELS_SLIDE_DURATION = float(os.getenv("REELS_SLIDE_DURATION", "2.3"))
DRY_RUN = os.getenv("DRY_RUN", "false").lower() == "true"
REQUEST_TIMEOUT = int(os.getenv("REQUEST_TIMEOUT", "120"))
EXCLUDED_SOURCES = [
    s.strip()
    for s in os.getenv("EXCLUDED_SOURCES", "কালবেলা,kalbela").split(",")
    if s.strip()
]

STATE_FILE = Path(os.getenv("REELS_STATE_FILE", "data/posted_reels.json"))


def load_reels_state():
    if not STATE_FILE.exists():
        return {"last_top_ids": [], "history": []}
    try:
        data = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return data
    except Exception:
        pass
    return {"last_top_ids": [], "history": []}


def save_reels_state(state):
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(STATE_FILE)


def build_reels_caption(articles):
    now_bd = datetime.now(timezone(timedelta(hours=6)))
    time_str = now_bd.strftime("%d %b %Y, %I:%M %p")
    lines = [
        f"🔥 শীর্ষ {len(articles)} সংবাদ বুলেটিন ({time_str})",
        "",
        "এক নজরে দেখে নিন দেশের ও বিশ্বের সর্বশেষ গুরুত্বপূর্ণ খবরসমূহ।",
        "",
        "🌐 বিস্তারিত পড়ুন: https://khobornama.info.bd",
        "",
        "#Khobornama #Top20News #BangladeshNews #NewsBulletin #Reels",
    ]
    return "\n".join(lines)


def _fb_check_json(response):
    try:
        data = response.json()
    except Exception:
        log.error("Facebook returned non-JSON (%s): %s", response.status_code, response.text[:500])
        response.raise_for_status()
        raise

    if "error" in data:
        err = data["error"]
        msg = err.get("message", "Unknown Facebook error")
        code = err.get("code", response.status_code)
        subcode = err.get("error_subcode", "")
        full_err = f"{code} (subcode {subcode}): {msg}" if subcode else f"{code}: {msg}"
        log.error("Facebook API Error: %s", full_err)
        raise RuntimeError(full_err)

    response.raise_for_status()
    return data


def publish_facebook_reel(video_path: Path, caption: str):
    if not FB_PAGE_ID or not FB_ACCESS_TOKEN:
        raise RuntimeError("FACEBOOK_PAGE_ID or FACEBOOK_PAGE_ACCESS_TOKEN is not set.")

    base_url = f"https://graph.facebook.com/{FB_API_VERSION}/{FB_PAGE_ID}/video_reels"
    file_size = video_path.stat().st_size

    # Step 1: Initialize Reels upload session
    log.info("[Facebook Reels] Step 1/3: Starting upload session (size=%d bytes)...", file_size)
    start_resp = requests.post(
        base_url,
        data={
            "upload_phase": "start",
            "access_token": FB_ACCESS_TOKEN,
        },
        timeout=REQUEST_TIMEOUT,
    )
    start_data = _fb_check_json(start_resp)
    video_id = start_data.get("video_id")
    upload_url = start_data.get("upload_url")
    if not video_id or not upload_url:
        raise RuntimeError(f"Facebook Reels start returned unexpected response: {start_data}")

    # Step 2: Upload video binary to rupload.facebook.com
    log.info("[Facebook Reels] Step 2/3: Uploading video binary (video_id=%s)...", video_id)
    with open(video_path, "rb") as vf:
        upload_resp = requests.post(
            upload_url,
            headers={
                "Authorization": f"OAuth {FB_ACCESS_TOKEN}",
                "offset": "0",
                "file_size": str(file_size),
            },
            data=vf,
            timeout=max(REQUEST_TIMEOUT, 300),
        )
    upload_data = _fb_check_json(upload_resp)
    if not upload_data.get("success", True):
        raise RuntimeError(f"Facebook Reels binary upload failed: {upload_data}")

    # Step 3: Finish & Publish
    log.info("[Facebook Reels] Step 3/3: Publishing Reel (video_id=%s)...", video_id)
    finish_resp = requests.post(
        base_url,
        data={
            "upload_phase": "finish",
            "video_id": video_id,
            "video_state": "PUBLISHED",
            "description": caption,
            "access_token": FB_ACCESS_TOKEN,
        },
        timeout=REQUEST_TIMEOUT,
    )
    finish_data = _fb_check_json(finish_resp)
    log.info("[Facebook Reels] Published successfully! video_id=%s | response=%s", video_id, finish_data)
    return video_id


def publish_telegram_video(video_path: Path, caption: str):
    if not BOT_TOKEN or not CHAT_ID:
        log.info("[Telegram] Credentials not set; skipping Telegram video.")
        return None
    endpoint = f"https://api.telegram.org/bot{BOT_TOKEN}/sendVideo"
    with open(video_path, "rb") as vf:
        resp = requests.post(
            endpoint,
            data={"chat_id": CHAT_ID, "caption": caption[:1024], "supports_streaming": "true"},
            files={"video": (video_path.name, vf, "video/mp4")},
            timeout=max(REQUEST_TIMEOUT, 300),
        )
    data = resp.json()
    if not data.get("ok"):
        raise RuntimeError(f"Telegram sendVideo failed: {data}")
    msg_id = data["result"].get("message_id")
    log.info("[Telegram] Video published successfully! message_id=%s", msg_id)
    return msg_id


def main():
    log.info("=== Starting Khobornama 6-Hourly Top %d Reels Publisher ===", REELS_NEWS_COUNT)
    log.info("Config: DRY_RUN=%s | SLIDE_DURATION=%.2fs", DRY_RUN, REELS_SLIDE_DURATION)

    articles = fetch_articles_from_api(limit=REELS_NEWS_COUNT, excluded_sources=EXCLUDED_SOURCES)
    if not articles:
        raise RuntimeError("No articles fetched from API for Reels generation.")

    log.info("Fetched %d articles for Top %d Reels.", len(articles), REELS_NEWS_COUNT)

    out_dir = Path("demo_forc_card_gen/output")
    out_dir.mkdir(parents=True, exist_ok=True)
    video_path = out_dir / "latest_top20_reels.mp4"

    generator = ReelsGenerator()
    generator.generate_reels(
        articles,
        output_path=video_path,
        slide_duration=REELS_SLIDE_DURATION,
    )

    caption = build_reels_caption(articles)

    if DRY_RUN:
        log.info("[DRY RUN] Generated Reels at %s (size=%d bytes). Skipping upload.", video_path, video_path.stat().st_size)
        return

    fb_video_id = None
    if FB_PAGE_ID and FB_ACCESS_TOKEN:
        fb_video_id = publish_facebook_reel(video_path, caption)
    else:
        log.warning("[Facebook] FACEBOOK_PAGE_ID or FACEBOOK_PAGE_ACCESS_TOKEN not set; skipping Facebook Reels.")

    if TELEGRAM_REELS_ENABLED:
        try:
            publish_telegram_video(video_path, caption)
        except Exception as exc:
            log.warning("[Telegram] Failed to send Reels video: %s", exc)

    # Save state
    state = load_reels_state()
    top_ids = [str(a.get("id")) for a in articles if a.get("id") is not None]
    state["last_top_ids"] = top_ids
    history = state.get("history", [])
    history.append({
        "published_at": datetime.now(timezone(timedelta(hours=6))).isoformat(),
        "count": len(articles),
        "fb_video_id": fb_video_id,
        "first_id": top_ids[0] if top_ids else None,
    })
    state["history"] = history[-50:]
    save_reels_state(state)

    if video_path.exists():
        video_path.unlink()


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"::error title=Reels Automation Failure::{exc}", flush=True)
        log.error("Reels automation failed: %s", exc)
        sys.exit(1)
