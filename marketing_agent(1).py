#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Opportunity AI - Independent Bale Channel Marketing Worker

This worker is intentionally independent from main.py.
Run it as a Render Background Worker:
    python marketing_agent.py

Required environment variables:
    BALE_BOT_TOKEN
    GROQ_API_KEY

Optional environment variables:
    BALE_CHANNEL_ID       default: @ForsatNama360
    OWNER_BALE_ID         optional private error/draft notifications
    GROQ_MODEL            default: openai/gpt-oss-20b
    GROQ_BASE_URL         default: https://api.groq.com/openai/v1
    TIMEZONE              default: Asia/Tehran
    POST_TIMES            default: 09:00,14:00,20:00
    DRY_RUN               default: true (set false to publish)
    MAX_POSTS_PER_DAY     default: 3
    STATE_FILE            default: marketing_agent_state.json
    LOG_LEVEL             default: INFO

Notes:
- No changes to main.py are required.
- The worker uses the existing Bale bot token. The bot must be an
  administrator of the target channel and have permission to post.
- DRY_RUN=true generates content and logs it without publishing.
- The content policy deliberately avoids buy/sell signals, guaranteed
  returns, fabricated prices, and unsupported financial claims.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import signal
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

from datetime import datetime, date
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

try:
    from openai import OpenAI
except ImportError:
    print("ERROR: package 'openai' is missing. Add openai to requirements.txt.")
    raise


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

BALE_BOT_TOKEN = os.getenv("BALE_BOT_TOKEN", "").strip()
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "").strip()

BALE_CHANNEL_ID = os.getenv("BALE_CHANNEL_ID", "@ForsatNama360").strip()
OWNER_BALE_ID = os.getenv("OWNER_BALE_ID", "").strip()

GROQ_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-20b").strip()
GROQ_BASE_URL = os.getenv(
    "GROQ_BASE_URL", "https://api.groq.com/openai/v1"
).strip()

TIMEZONE_NAME = os.getenv("TIMEZONE", "Asia/Tehran").strip()
POST_TIMES_RAW = os.getenv("POST_TIMES", "09:00,14:00,20:00").strip()
DRY_RUN = os.getenv("DRY_RUN", "true").strip().lower() in {
    "1", "true", "yes", "on"
}
MAX_POSTS_PER_DAY = max(1, int(os.getenv("MAX_POSTS_PER_DAY", "3")))
STATE_FILE = Path(
    os.getenv("STATE_FILE", "marketing_agent_state.json").strip()
)
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO").upper()

BALE_API_BASE = f"https://tapi.bale.ai/bot{BALE_BOT_TOKEN}"
HTTP_TIMEOUT = 25
LOOP_INTERVAL_SECONDS = 20
MAX_BALE_MESSAGE_LENGTH = 3500
RSS_QUERY = "طلا فارکس اقتصاد بازارهای مالی ایران"
RSS_URL = (
    "https://news.google.com/rss/search?"
    + urllib.parse.urlencode(
        {"q": RSS_QUERY, "hl": "fa", "gl": "IR", "ceid": "IR:fa"}
    )
)

STOP_REQUESTED = False

logging.basicConfig(
    level=getattr(logging, LOG_LEVEL, logging.INFO),
    format="%(asctime)s | %(levelname)s | marketing_agent | %(message)s",
    stream=sys.stdout,
)
logger = logging.getLogger("opportunity_marketing")


# ---------------------------------------------------------------------------
# Initialization and validation
# ---------------------------------------------------------------------------

def load_timezone() -> ZoneInfo:
    try:
        return ZoneInfo(TIMEZONE_NAME)
    except ZoneInfoNotFoundError as exc:
        raise RuntimeError(
            f"Timezone '{TIMEZONE_NAME}' is unavailable. "
            "Use a valid IANA timezone such as Asia/Tehran."
        ) from exc


TZ = load_timezone()


def parse_post_times(raw: str) -> list[str]:
    values: list[str] = []
    for item in raw.split(","):
        item = item.strip()
        if not item:
            continue
        try:
            parsed = datetime.strptime(item, "%H:%M").strftime("%H:%M")
        except ValueError as exc:
            raise ValueError(
                f"Invalid POST_TIMES entry: {item!r}. Expected HH:MM."
            ) from exc
        if parsed not in values:
            values.append(parsed)

    if not values:
        raise ValueError("POST_TIMES must contain at least one HH:MM time.")
    return sorted(values)


POST_TIMES = parse_post_times(POST_TIMES_RAW)


def validate_configuration() -> None:
    missing = []
    if not BALE_BOT_TOKEN:
        missing.append("BALE_BOT_TOKEN")
    if not GROQ_API_KEY:
        missing.append("GROQ_API_KEY")
    if not BALE_CHANNEL_ID:
        missing.append("BALE_CHANNEL_ID")

    if missing:
        raise RuntimeError(
            "Missing required environment variables: " + ", ".join(missing)
        )

    if BALE_CHANNEL_ID.startswith("https://"):
        raise RuntimeError(
            "BALE_CHANNEL_ID must be a channel username or numeric chat ID, "
            "not a URL. Example: @ForsatNama360"
        )


# ---------------------------------------------------------------------------
# Persistent local state (best-effort on Render without a persistent disk)
# ---------------------------------------------------------------------------

def load_state() -> dict[str, Any]:
    if not STATE_FILE.exists():
        return {"published": {}, "last_run": None}

    try:
        data = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("State root must be a JSON object.")
        if not isinstance(data.get("published"), dict):
            data["published"] = {}
        return data
    except Exception:
        logger.exception("Could not read state file; starting with empty state.")
        return {"published": {}, "last_run": None}


def save_state(state: dict[str, Any]) -> None:
    temporary = STATE_FILE.with_suffix(STATE_FILE.suffix + ".tmp")
    temporary.write_text(
        json.dumps(state, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    temporary.replace(STATE_FILE)


def make_post_key(local_date: date, slot: str) -> str:
    return f"{local_date.isoformat()}:{slot}"


# ---------------------------------------------------------------------------
# HTTP and Bale API
# ---------------------------------------------------------------------------

def http_json(
    url: str,
    payload: dict[str, Any],
    timeout: int = HTTP_TIMEOUT,
) -> dict[str, Any]:
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=body,
        headers={
            "Content-Type": "application/json; charset=utf-8",
            "User-Agent": "OpportunityAI-MarketingWorker/1.0",
        },
        method="POST",
    )

    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        error_body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(
            f"HTTP {exc.code} from {url}: {error_body[:1000]}"
        ) from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Network error calling {url}: {exc}") from exc

    try:
        result = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise RuntimeError(
            f"Non-JSON response from {url}: {raw[:500]}"
        ) from exc

    if not isinstance(result, dict):
        raise RuntimeError(f"Unexpected API response: {raw[:500]}")
    return result


def bale_send_message(chat_id: str, text: str) -> dict[str, Any]:
    """Send a text message to a Bale user or channel."""
    if not text.strip():
        raise ValueError("Refusing to send an empty Bale message.")

    chunks: list[str] = []
    remaining = text.strip()
    while remaining:
        if len(remaining) <= MAX_BALE_MESSAGE_LENGTH:
            chunks.append(remaining)
            break

        split_at = remaining.rfind("\n", 0, MAX_BALE_MESSAGE_LENGTH)
        if split_at < int(MAX_BALE_MESSAGE_LENGTH * 0.6):
            split_at = MAX_BALE_MESSAGE_LENGTH

        chunks.append(remaining[:split_at].strip())
        remaining = remaining[split_at:].strip()

    last_result: dict[str, Any] = {}
    for chunk in chunks:
        last_result = http_json(
            f"{BALE_API_BASE}/sendMessage",
            {"chat_id": chat_id, "text": chunk},
        )
        if last_result.get("ok") is False:
            raise RuntimeError(
                "Bale sendMessage failed: "
                + str(last_result.get("description", last_result))
            )
    return last_result


def notify_owner(message: str) -> None:
    if not OWNER_BALE_ID:
        return
    try:
        bale_send_message(OWNER_BALE_ID, message[:MAX_BALE_MESSAGE_LENGTH])
    except Exception:
        logger.exception("Could not notify owner on Bale.")


# ---------------------------------------------------------------------------
# Current headlines (RSS)
# ---------------------------------------------------------------------------

def fetch_recent_headlines(limit: int = 6) -> list[dict[str, str]]:
    request = urllib.request.Request(
        RSS_URL,
        headers={"User-Agent": "Mozilla/5.0 OpportunityAI/1.0"},
        method="GET",
    )

    try:
        with urllib.request.urlopen(request, timeout=HTTP_TIMEOUT) as response:
            xml_data = response.read()
    except Exception:
        logger.exception("RSS fetch failed; content generation will use evergreen topics.")
        return []

    try:
        root = ET.fromstring(xml_data)
    except ET.ParseError:
        logger.exception("RSS feed returned invalid XML.")
        return []

    items: list[dict[str, str]] = []
    for item in root.findall(".//item")[:limit]:
        title = (item.findtext("title") or "").strip()
        link = (item.findtext("link") or "").strip()
        source_node = item.find("source")
        source = (
            (source_node.text or "").strip()
            if source_node is not None
            else ""
        )
        pub_date = (item.findtext("pubDate") or "").strip()

        if title:
            items.append(
                {
                    "title": title[:350],
                    "link": link[:700],
                    "source": source[:120],
                    "published": pub_date[:120],
                }
            )

    return items


# ---------------------------------------------------------------------------
# AI content generation
# ---------------------------------------------------------------------------

def build_ai_client() -> OpenAI:
    return OpenAI(
        api_key=GROQ_API_KEY,
        base_url=GROQ_BASE_URL,
        timeout=45.0,
        max_retries=2,
    )


def content_topic(slot: str, local_day: date) -> str:
    """Rotate content formats to reduce repetitive posts."""
    topics = [
        "آموزش سواد مالی و مدیریت ریسک برای تازه‌کارها",
        "آموزش مفاهیم طلا، ارز و بازارهای جهانی",
        "یک نکته کاربردی برای تشخیص خبر معتبر از شایعه مالی",
        "پرسش تعاملی درباره عادت‌های مالی و مدیریت سرمایه",
        "توضیح ساده یک مفهوم اقتصادی و اثر احتمالی آن",
        "اشتباهات رایج معامله‌گران و راه‌های کنترل آن‌ها",
        "راهنمای استفاده مسئولانه از تقویم اقتصادی",
    ]
    digest = hashlib.sha256(
        f"{local_day.isoformat()}:{slot}".encode("utf-8")
    ).digest()
    return topics[int.from_bytes(digest[:2], "big") % len(topics)]


def generate_post(
    client: OpenAI,
    slot: str,
    local_now: datetime,
    headlines: list[dict[str, str]],
) -> str:
    topic = content_topic(slot, local_now.date())

    if headlines:
        headline_text = json.dumps(
            headlines, ensure_ascii=False, indent=2
        )
    else:
        headline_text = "در حال حاضر تیتر خبری قابل اتکایی دریافت نشد."

    system_prompt = """
تو نویسنده و سردبیر فارسی‌زبان کانال «فرصت نما» هستی.
هدف: تولید یک پست مفید، دقیق، خوانا و تعاملی برای مخاطبان علاقه‌مند به
اقتصاد، طلا، فارکس و سواد مالی.

قوانین قطعی:
1) فقط از اطلاعاتی استفاده کن که در ورودی آمده است. اگر تیتر خبر مبهم است،
   آن را به‌عنوان واقعیت قطعی بازگو نکن.
2) قیمت لحظه‌ای، درصد تغییر، زمان رویداد، آمار یا نقل‌قول نساز.
3) توصیه خرید/فروش، سیگنال معاملاتی یا وعده سود نده.
4) هیچ سود تضمینی، درآمد قطعی یا ادعای «بدون ریسک» مطرح نکن.
5) اگر از خبر استفاده می‌کنی، نام منبع و لینک همان خبر را در انتهای پست
   بیاور؛ اگر لینک وجود ندارد، خبر را حذف کن.
6) از تیترهای فریبنده، ترساندن مخاطب و اغراق دوری کن.
7) متن فارسی روان، پاراگراف‌های کوتاه و حداکثر 1800 نویسه باشد.
8) در پایان فقط یک دعوت محترمانه به مشارکت یا دنبال‌کردن کانال بیاور.
9) هشتگ‌ها حداکثر 3 مورد باشند.
10) خروجی فقط متن نهایی پست باشد؛ توضیح درباره فرایند تولید ننویس.
11) اگر داده خبری کافی نیست، یک محتوای آموزشی عمومی و ماندگار تولید کن.
"""

    user_prompt = f"""
تاریخ و ساعت محلی: {local_now.strftime("%Y-%m-%d %H:%M")} ({TIMEZONE_NAME})
نوبت انتشار: {slot}
موضوع پیشنهادی: {topic}

تیترهای دریافتی از RSS:
{headline_text}

یک پست مستقل و ارزشمند برای کانال فرصت نما بنویس.
اگر تیترها به موضوع مرتبط نیستند یا برای نتیجه‌گیری کافی نیستند،
از آن‌ها استفاده نکن و محتوای آموزشی بنویس.
"""

    response = client.chat.completions.create(
        model=GROQ_MODEL,
        messages=[
            {"role": "system", "content": system_prompt.strip()},
            {"role": "user", "content": user_prompt.strip()},
        ],
        temperature=0.65,
        max_completion_tokens=1100,
    )

    content = response.choices[0].message.content
    if not content or not content.strip():
        raise RuntimeError("Groq returned an empty content response.")

    post = content.strip()
    if len(post) > 3000:
        post = post[:2950].rsplit("\n", 1)[0].strip()

    return post


# ---------------------------------------------------------------------------
# Safety checks and publishing
# ---------------------------------------------------------------------------

def validate_generated_post(post: str) -> None:
    if len(post.strip()) < 80:
        raise RuntimeError("Generated post is too short; refusing to publish.")

    forbidden_phrases = [
        "سود تضمینی",
        "درآمد تضمینی",
        "بدون ریسک",
        "سیگنال خرید",
        "سیگنال فروش",
        "همین الان بخرید",
        "همین الان بفروشید",
    ]
    lowered = post.replace("ي", "ی").replace("ك", "ک")
    for phrase in forbidden_phrases:
        if phrase in lowered:
            raise RuntimeError(
                f"Safety filter blocked generated post (phrase: {phrase})."
            )


def publish_post(post: str) -> bool:
    if DRY_RUN:
        logger.info("DRY_RUN=true; post was generated but NOT published.")
        logger.info("----- GENERATED POST START -----\n%s\n----- GENERATED POST END -----", post)
        notify_owner(
            "🧪 پیش‌نویس آزمایشی فرصت نما (منتشر نشده):\n\n"
            + post[:2500]
        )
        return False

    result = bale_send_message(BALE_CHANNEL_ID, post)
    logger.info(
        "Post sent to %s. Bale response: %s",
        BALE_CHANNEL_ID,
        json.dumps(result, ensure_ascii=False)[:1000],
    )
    return True


def run_slot(
    client: OpenAI,
    state: dict[str, Any],
    slot: str,
    local_now: datetime,
) -> None:
    key = make_post_key(local_now.date(), slot)
    if key in state["published"]:
        return

    logger.info("Preparing scheduled post for slot %s", slot)
    headlines = fetch_recent_headlines()
    post = generate_post(client, slot, local_now, headlines)
    validate_generated_post(post)

    was_published = publish_post(post)

    # In dry-run mode, mark the slot as processed too, so the worker
    # does not send the same preview every 20 seconds.
    state["published"][key] = {
        "processed_at": local_now.isoformat(),
        "published": was_published,
        "dry_run": DRY_RUN,
        "post_hash": hashlib.sha256(post.encode("utf-8")).hexdigest(),
    }
    state["last_run"] = local_now.isoformat()

    # Keep only the most recent 45 days of slot records.
    cutoff = (local_now.date().toordinal() - 45)
    cleaned: dict[str, Any] = {}
    for old_key, value in state["published"].items():
        try:
            old_date = date.fromisoformat(old_key.split(":", 1)[0])
            if old_date.toordinal() >= cutoff:
                cleaned[old_key] = value
        except Exception:
            continue
    state["published"] = cleaned
    save_state(state)


# ---------------------------------------------------------------------------
# Main worker loop
# ---------------------------------------------------------------------------

def request_stop(signum: int, frame: Any) -> None:
    global STOP_REQUESTED
    STOP_REQUESTED = True
    logger.info("Received signal %s; stopping gracefully.", signum)


def main() -> None:
    validate_configuration()

    client = build_ai_client()
    state = load_state()

    logger.info("Opportunity AI marketing worker started.")
    logger.info("Channel: %s", BALE_CHANNEL_ID)
    logger.info("Timezone: %s", TIMEZONE_NAME)
    logger.info("Post times: %s", ", ".join(POST_TIMES))
    logger.info("DRY_RUN: %s", DRY_RUN)
    logger.info("Model: %s", GROQ_MODEL)

    signal.signal(signal.SIGTERM, request_stop)
    signal.signal(signal.SIGINT, request_stop)

    while not STOP_REQUESTED:
        try:
            local_now = datetime.now(TZ)
            today_key_prefix = local_now.date().isoformat() + ":"

            processed_today = sum(
                1
                for key in state["published"]
                if key.startswith(today_key_prefix)
            )

            if processed_today < MAX_POSTS_PER_DAY:
                current_slot = local_now.strftime("%H:%M")
                if current_slot in POST_TIMES:
                    run_slot(client, state, current_slot, local_now)

        except Exception as exc:
            logger.exception("Worker cycle failed: %s", exc)
            notify_owner(
                "⚠️ خطا در سیستم بازاریابی فرصت نما:\n"
                + str(exc)[:1800]
            )

        # Sleep in short intervals so Render can stop the worker cleanly.
        for _ in range(LOOP_INTERVAL_SECONDS):
            if STOP_REQUESTED:
                break
            time.sleep(1)

    logger.info("Opportunity AI marketing worker stopped.")


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        logger.exception("Fatal startup error: %s", error)
        sys.exit(1)
