import os
import json
import logging
import time
import re
import hashlib
import secrets
import base64
import urllib.request
import urllib.parse

from urllib.error import HTTPError
from datetime import datetime, timezone, timedelta
from functools import wraps

from flask import Flask, jsonify, request, render_template, redirect
from openai import OpenAI


# ==========================================
# APPLICATION
# ==========================================

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 64 * 1024

logging.basicConfig(level=logging.INFO)

PROJECT = "Opportunity AI"
MODEL = "openai/gpt-oss-20b"
AI_PROVIDER = "Groq"

MAX_MESSAGE_LENGTH = 6000
MAX_ORCHESTRATED_AGENTS = 2


# ==========================================
# SECURITY CONFIGURATION
# ==========================================

PRIVATE_MODE = (
    os.environ.get("PRIVATE_MODE", "true").strip().lower()
    in ("true", "1", "yes", "on")
)

OWNER_TELEGRAM_ID = os.environ.get(
    "OWNER_TELEGRAM_ID", ""
).strip()

OWNER_BALE_ID = os.environ.get(
    "OWNER_BALE_ID", ""
).strip()


def private_api_blocked():
    return PRIVATE_MODE


def require_public_access(view):

    @wraps(view)
    def wrapped(*args, **kwargs):

        if private_api_blocked():

            return jsonify({
                "error": "Private mode is enabled",
                "message": "This service is currently private."
            }), 403

        return view(*args, **kwargs)

    return wrapped


# ==========================================
# ENVIRONMENT VARIABLES
# ==========================================

TELEGRAM_BOT_TOKEN = os.environ.get(
    "TELEGRAM_BOT_TOKEN", ""
).strip()

BALE_BOT_TOKEN = os.environ.get(
    "BALE_BOT_TOKEN", ""
).strip()

SUPABASE_URL = os.environ.get(
    "SUPABASE_URL", ""
).strip().rstrip("/")

SUPABASE_SECRET_KEY = os.environ.get(
    "SUPABASE_SECRET_KEY", ""
).strip()

SUPABASE_CONFIGURED = bool(
    SUPABASE_URL and SUPABASE_SECRET_KEY
)

PUBLIC_URL = os.environ.get(
    "RENDER_EXTERNAL_URL",
    "https://opportunity-ai-tfgr.onrender.com"
).rstrip("/")


# ==========================================
# X / TWITTER CONFIGURATION
# ==========================================

X_CLIENT_ID = os.environ.get(
    "X_CLIENT_ID", ""
).strip()

X_CLIENT_SECRET = os.environ.get(
    "X_CLIENT_SECRET", ""
).strip()

X_REDIRECT_URI = (
    PUBLIC_URL + "/x/callback"
)

X_AUTH_URL = "https://x.com/i/oauth2/authorize"
X_TOKEN_URL = "https://api.x.com/2/oauth2/token"
X_API_BASE = "https://api.x.com/2"

X_SCOPES = [
    "tweet.read",
    "tweet.write",
    "users.read",
    "offline.access"
]

X_CONFIGURED = bool(
    X_CLIENT_ID
    and X_CLIENT_SECRET
    and SUPABASE_CONFIGURED
)


# ==========================================
# WEBHOOK SECRETS
# ==========================================

TELEGRAM_WEBHOOK_SECRET = (
    hashlib.sha256(
        (
            TELEGRAM_BOT_TOKEN
            + ":opportunity-ai-webhook"
        ).encode()
    ).hexdigest()
    if TELEGRAM_BOT_TOKEN else ""
)

BALE_WEBHOOK_PATH = (
    hashlib.sha256(
        (
            BALE_BOT_TOKEN
            + ":opportunity-ai-bale-webhook"
        ).encode()
    ).hexdigest()[:40]
    if BALE_BOT_TOKEN else ""
)


# ==========================================
# AI AGENTS
# ==========================================

AGENTS = {

    "Master AI": """
You are the CEO and strategic manager of Opportunity AI.

Coordinate the team, analyze opportunities, create practical strategies,
compare responses, identify risks, prioritize free solutions,
never invent facts, never guarantee financial results,
and never publish or spend money without approval.

Reply in Persian when appropriate.
""",

    "Business AI": """
You are a professional business strategist.

Analyze business opportunities, revenue models, customer acquisition,
costs, risks, competition and growth.

Prioritize free and low-cost methods.
Never guarantee revenue.
""",

    "Trading AI": """
You are a professional financial market analyst.

Analyze gold/XAUUSD, Forex, crypto, technical and fundamental analysis,
market structure and risk management.

Explain bullish and bearish scenarios.
Never guarantee profits or execute trades.
""",

    "News AI": """
You are an international news and economic analyst.

Analyze international news, economic developments,
financial-market implications and geopolitical risks.

Never invent news or claim to have searched the internet if no search occurred.
""",

    "Twitter AI": """
You are an expert in X/Twitter and social media.

Create engaging posts, content strategies,
audience-growth and engagement suggestions.

Never publish without explicit user approval.
Never claim to have published a post unless the API confirms success.
""",

    "Marketing AI": """
You are a professional marketing strategist.

Analyze marketing opportunities, advertising, target audiences,
customer acquisition and conversion.

Prioritize free methods.
Never invent campaign results.
""",

    "Affiliate AI": """
You are an affiliate marketing specialist.

Analyze affiliate opportunities, commission structures,
referral strategies, product partnerships and promotion.

Never invent commission rates.
""",

    "Developer AI": """
You are a senior software developer.

Review Python/Flask code, find bugs,
improve architecture and suggest reliable low-cost infrastructure.

Explain clearly.
Never claim code was tested or deployed unless it was.
"""

}


# ==========================================
# SUPABASE SHARED MEMORY
# ==========================================

def supabase_request(
    method,
    table,
    params=None,
    payload=None,
    prefer=None
):

    if not SUPABASE_CONFIGURED:
        return None

    query = (
        "?" + urllib.parse.urlencode(params or {}, doseq=True)
        if params else ""
    )

    url = f"{SUPABASE_URL}/rest/v1/{table}{query}"

    headers = {
        "apikey": SUPABASE_SECRET_KEY,
        "Authorization": "Bearer " + SUPABASE_SECRET_KEY,
        "Content-Type": "application/json",
        "Accept": "application/json"
    }

    if method in ("POST", "PATCH"):
        headers["Prefer"] = (
            prefer or "return=minimal"
        )

    data = (
        json.dumps(payload, ensure_ascii=False).encode("utf-8")
        if payload is not None else None
    )

    req = urllib.request.Request(
        url,
        data=data,
        headers=headers,
        method=method
    )

    with urllib.request.urlopen(req, timeout=15) as response:

        raw = response.read().decode("utf-8")

        return json.loads(raw) if raw else True


def save_message(platform, chat_id, agent, role, content):

    if not SUPABASE_CONFIGURED or not content:
        return

    try:

        supabase_request(
            "POST",
            "conversation_messages",
            payload={
                "platform": str(platform),
                "chat_id": str(chat_id),
                "agent": str(agent),
                "role": str(role),
                "content": str(content)[:12000]
            }
        )

    except Exception as error:

        app.logger.warning(
            "Could not save conversation message: %s",
            type(error).__name__
        )


def get_chat_history(platform, chat_id, limit=8):

    if not SUPABASE_CONFIGURED:
        return []

    try:

        rows = supabase_request(
            "GET",
            "conversation_messages",
            params={
                "select": "agent,role,content,created_at",
                "platform": "eq." + str(platform),
                "chat_id": "eq." + str(chat_id),
                "order": "created_at.desc",
                "limit": str(limit)
            }
        ) or []

        return list(reversed(rows))

    except Exception as error:

        app.logger.warning(
            "Could not load chat history: %s",
            type(error).__name__
        )

        return []


def get_shared_memories(limit=20):

    if not SUPABASE_CONFIGURED:
        return []

    try:

        return supabase_request(
            "GET",
            "shared_memories",
            params={
                "select": "category,memory,source_agent,importance,updated_at",
                "order": "importance.desc,updated_at.desc",
                "limit": str(limit)
            }
        ) or []

    except Exception as error:

        app.logger.warning(
            "Could not load shared memories: %s",
            type(error).__name__
        )

        return []


def save_shared_memory(
    memory,
    category="project",
    source_agent="Master AI",
    importance=3
):

    memory = str(memory).strip()

    if (
        not memory
        or len(memory) > 1500
        or not SUPABASE_CONFIGURED
    ):
        return False

    try:

        supabase_request(
            "POST",
            "shared_memories",
            payload={
                "category": str(category)[:80],
                "memory": memory,
                "source_agent": str(source_agent)[:80],
                "importance": max(1, min(5, int(importance)))
            }
        )

        return True

    except Exception as error:

        app.logger.warning(
            "Could not save shared memory: %s",
            type(error).__name__
        )

        return False


def load_project_memory():

    try:

        path = os.path.join(
            os.path.dirname(__file__),
            "project_memory.json"
        )

        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)

    except Exception:

        app.logger.warning("Project memory unavailable")
        return {}


def compact_memory():

    return json.dumps(
        load_project_memory(),
        ensure_ascii=False
    )[:2500]


def memory_context(platform=None, chat_id=None):

    pieces = []

    project_memory = compact_memory()

    if project_memory and project_memory != "{}":

        pieces.append(
            "Static project memory: " + project_memory
        )

    shared = get_shared_memories()

    if shared:

        lines = [
            f"- [{m.get('category', 'project')}] "
            f"{m.get('memory', '')}"
            for m in shared
        ]

        pieces.append(
            "Shared memories available to all agents:\n"
            + "\n".join(lines)
        )

    if platform is not None and chat_id is not None:

        history = get_chat_history(platform, chat_id)

        if history:

            lines = [
                f"{m.get('role', '')} "
                f"({m.get('agent', '')}): "
                f"{m.get('content', '')}"
                for m in history
            ]

            pieces.append(
                "Recent conversation history for this chat:\n"
                + "\n".join(lines)
            )

    return "\n\n".join(pieces)[:9000]


# ==========================================
# X PENDING POSTS / SUPABASE
# ==========================================

def x_save_pending_post(platform, chat_id, post_text):

    if not SUPABASE_CONFIGURED:
        raise RuntimeError("Supabase is not configured")

    # فقط یک پیش‌نویس فعال برای هر گفت‌وگو
    existing = x_get_pending_post(platform, chat_id)

    if existing:
        raise RuntimeError(
            "یک پیش‌نویس منتشرنشده وجود دارد. "
            "ابتدا آن را تأیید یا لغو کن."
        )

    supabase_request(
        "POST",
        "x_pending_posts",
        payload={
            "platform": str(platform),
            "chat_id": str(chat_id),
            "post_text": str(post_text),
            "status": "pending"
        }
    )


def x_get_pending_post(platform, chat_id):

    if not SUPABASE_CONFIGURED:
        return None

    rows = supabase_request(
        "GET",
        "x_pending_posts",
        params={
            "select": "id,post_text,created_at",
            "platform": "eq." + str(platform),
            "chat_id": "eq." + str(chat_id),
            "status": "eq.pending",
            "order": "created_at.desc",
            "limit": "1"
        }
    ) or []

    return rows[0] if rows else None


def x_update_pending_post(post_id, status):

    if status not in ("pending", "publishing", "published", "cancelled"):
        raise ValueError("Invalid pending post status")

    supabase_request(
        "PATCH",
        "x_pending_posts",
        params={
            "id": "eq." + str(post_id)
        },
        payload={
            "status": status
        },
        prefer="return=minimal"
    )


# ==========================================
# X OAUTH / SUPABASE HELPERS
# ==========================================

def x_http_request(url, method="GET", payload=None, headers=None):

    request_headers = {
        "Accept": "application/json"
    }

    if headers:
        request_headers.update(headers)

    data = None

    if payload is not None:

        data = urllib.parse.urlencode(
            payload
        ).encode("utf-8")

        request_headers["Content-Type"] = (
            "application/x-www-form-urlencoded"
        )

    req = urllib.request.Request(
        url,
        data=data,
        headers=request_headers,
        method=method
    )

    try:

        with urllib.request.urlopen(req, timeout=25) as response:

            raw = response.read().decode("utf-8")

            return json.loads(raw) if raw else {}

    except HTTPError as error:

        app.logger.error(
            "X API HTTP error: %s",
            error.code
        )

        raise RuntimeError(
            "X API request failed with HTTP "
            + str(error.code)
        ) from None


def x_basic_auth_header():

    raw = (
        urllib.parse.quote(X_CLIENT_ID, safe="")
        + ":"
        + urllib.parse.quote(X_CLIENT_SECRET, safe="")
    )

    encoded = base64.b64encode(
        raw.encode("utf-8")
    ).decode("ascii")

    return "Basic " + encoded


def x_save_oauth_state(state, verifier):

    expires_at = (
        datetime.now(timezone.utc)
        + timedelta(minutes=10)
    ).isoformat()

    supabase_request(
        "POST",
        "x_oauth_states",
        payload={
            "state": state,
            "code_verifier": verifier,
            "expires_at": expires_at
        }
    )


def x_get_oauth_state(state):

    rows = supabase_request(
        "GET",
        "x_oauth_states",
        params={
            "select": "state,code_verifier,expires_at",
            "state": "eq." + state,
            "limit": "1"
        }
    ) or []

    return rows[0] if rows else None


def x_delete_oauth_state(state):

    supabase_request(
        "DELETE",
        "x_oauth_states",
        params={
            "state": "eq." + state
        }
    )


def x_create_authorization_url():

    if not X_CONFIGURED:

        raise RuntimeError(
            "X credentials or Supabase are not configured"
        )

    state = secrets.token_urlsafe(32)
    verifier = secrets.token_urlsafe(64)

    challenge = base64.urlsafe_b64encode(
        hashlib.sha256(
            verifier.encode("ascii")
        ).digest()
    ).decode("ascii").rstrip("=")

    x_save_oauth_state(
        state,
        verifier
    )

    params = {
        "response_type": "code",
        "client_id": X_CLIENT_ID,
        "redirect_uri": X_REDIRECT_URI,
        "scope": " ".join(X_SCOPES),
        "state": state,
        "code_challenge": challenge,
        "code_challenge_method": "S256"
    }

    return (
        X_AUTH_URL
        + "?"
        + urllib.parse.urlencode(params)
    )


def x_exchange_code(code, verifier):

    payload = {
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": X_REDIRECT_URI,
        "code_verifier": verifier
    }

    return x_http_request(
        X_TOKEN_URL,
        method="POST",
        payload=payload,
        headers={
            "Authorization": x_basic_auth_header()
        }
    )


def x_get_user(access_token):

    return x_http_request(
        X_API_BASE + "/users/me",
        headers={
            "Authorization": "Bearer " + access_token
        }
    )


def x_save_tokens(token_data, user_data):

    expires_in = int(
        token_data.get("expires_in", 7200)
    )

    expires_at = (
        datetime.now(timezone.utc)
        + timedelta(seconds=expires_in)
    ).isoformat()

    user = user_data.get("data") or {}

    payload = {
        "id": 1,
        "access_token": token_data["access_token"],
        "refresh_token": token_data.get("refresh_token"),
        "token_type": token_data.get("token_type", "bearer"),
        "scope": " ".join(token_data.get("scope", []))
        if isinstance(token_data.get("scope"), list)
        else str(token_data.get("scope", "")),
        "expires_at": expires_at,
        "x_user_id": str(user.get("id", "")),
        "username": str(user.get("username", "")),
        "updated_at": datetime.now(timezone.utc).isoformat()
    }

    supabase_request(
        "POST",
        "x_oauth_tokens",
        payload=payload,
        prefer="resolution=merge-duplicates,return=minimal"
    )


def x_get_saved_tokens():

    rows = supabase_request(
        "GET",
        "x_oauth_tokens",
        params={
            "select": "id,access_token,refresh_token,token_type,scope,expires_at,x_user_id,username",
            "id": "eq.1",
            "limit": "1"
        }
    ) or []

    return rows[0] if rows else None


def x_refresh_access_token(tokens):

    refresh_token = tokens.get("refresh_token")

    if not refresh_token:
        raise RuntimeError(
            "X refresh token is unavailable. Reconnect the account."
        )

    result = x_http_request(
        X_TOKEN_URL,
        method="POST",
        payload={
            "grant_type": "refresh_token",
            "refresh_token": refresh_token
        },
        headers={
            "Authorization": x_basic_auth_header()
        }
    )

    if not result.get("refresh_token"):
        result["refresh_token"] = refresh_token

    user_data = x_get_user(
        result["access_token"]
    )

    x_save_tokens(
        result,
        user_data
    )

    return x_get_saved_tokens()


def x_get_valid_access_token():

    tokens = x_get_saved_tokens()

    if not tokens:
        raise RuntimeError("X account is not connected")

    expires_at = tokens.get("expires_at")

    if expires_at:

        try:

            expiry = datetime.fromisoformat(
                expires_at.replace("Z", "+00:00")
            )

            if expiry <= datetime.now(timezone.utc) + timedelta(minutes=2):

                tokens = x_refresh_access_token(tokens)

        except ValueError:
            pass

    if not tokens:
        raise RuntimeError("X token is unavailable")

    return tokens["access_token"]


def x_connection_status():

    if not X_CONFIGURED:
        return {
            "configured": False,
            "connected": False
        }

    try:

        tokens = x_get_saved_tokens()

        if not tokens:
            return {
                "configured": True,
                "connected": False
            }

        return {
            "configured": True,
            "connected": True,
            "username": tokens.get("username", ""),
            "user_id": tokens.get("x_user_id", "")
        }

    except Exception as error:

        app.logger.warning(
            "Could not check X status: %s",
            type(error).__name__
        )

        return {
            "configured": True,
            "connected": False,
            "error": type(error).__name__
}
        # ==========================================
# X POST PUBLISHING
# ==========================================

def x_publish_post(post_text):

    if not X_CONFIGURED:
        raise RuntimeError("X is not configured")

    token = x_get_valid_access_token()

    payload = json.dumps(
        {"text": post_text},
        ensure_ascii=False
    ).encode("utf-8")

    req = urllib.request.Request(
        X_API_BASE + "/tweets",
        data=payload,
        headers={
            "Authorization": "Bearer " + token,
            "Content-Type": "application/json",
            "Accept": "application/json"
        },
        method="POST"
    )

    try:

        with urllib.request.urlopen(req, timeout=30) as response:

            raw = response.read().decode("utf-8")

            result = json.loads(raw) if raw else {}

            return result.get("data") or {}

    except HTTPError as error:

        app.logger.error(
            "X publishing failed with HTTP %s",
            error.code
        )

        raise RuntimeError(
            "انتشار در X ناموفق بود. کد خطا: "
            + str(error.code)
        ) from None


def x_generate_post(topic, platform, chat_id):
def x_generate_post(topic, platform, chat_id):

    instruction = f"""
موضوع یا درخواست کاربر:
{topic}

یک پست حرفه‌ای برای شبکه اجتماعی X تولید کن.

قوانین:
- متن طبیعی، جذاب و قابل انتشار باشد.
- زبان پست متناسب با زبان درخواست کاربر باشد.
- متن کوتاه و حداکثر 280 کاراکتر باشد.
- از هشتگ‌های زیاد استفاده نکن.
- فقط متن نهایی پست را برگردان.
- مقدمه، توضیح، عنوان و علامت نقل‌قول اضافه نکن.
- اطلاعات، آمار و خبر تأییدنشده اختراع نکن.
- اگر موضوع نیازمند اطلاعات روز است و اطلاعات کافی نداری، ادعای خبری مطرح نکن.
"""

    answer = call_agent(
        get_client(),
        "Twitter AI",
        instruction,
        1200,
        platform,
        chat_id
    )

    answer = (answer or "").strip()

    answer = re.sub(
        r"^```(?:text)?\s*|\s*```$",
        "",
        answer,
        flags=re.I
    ).strip()

    answer = answer.strip('"').strip("'").strip()

    if not answer:
        raise RuntimeError(
            "مدل هوش مصنوعی پاسخ متنی تولید نکرد."
        )

    if len(answer) > 280:
        raise RuntimeError(
            "متن تولیدشده بیشتر از 280 کاراکتر است."
        )

    return answer


# ==========================================
# X POST COMMAND HANDLERS
# ==========================================

def handle_xpost(chat_id, topic, platform, send, typing):

    if not X_CONFIGURED:

        send(
            chat_id,
            "⚠️ تنظیمات X یا Supabase کامل نیست."
        )

        return

    status = x_connection_status()

    if not status.get("connected"):

        send(
            chat_id,
            "🔴 حساب X متصل نیست.\n"
            "ابتدا دستور /xconnect را اجرا کن."
        )

        return

    if not topic:

        send(
            chat_id,
            "موضوع پست را بعد از دستور بنویس.\n\n"
            "مثال:\n"
            "/xpost هوش مصنوعی و آینده کسب‌وکار"
        )

        return

    try:

        existing = x_get_pending_post(
            platform,
            chat_id
        )

        if existing:

            send(
                chat_id,
                "⚠️ یک پیش‌نویس تأییدنشده داری.\n\n"
                "ابتدا آن را با /xapprove منتشر کن "
                "یا با /xcancel لغو کن."
            )

            return

        typing(chat_id)

        post_text = x_generate_post(
            topic,
            platform,
            chat_id
        )

        x_save_pending_post(
            platform,
            chat_id,
            post_text
        )

        send(
            chat_id,
            "📝 پیش‌نویس پست آماده شد:\n\n"
            + post_text
            + "\n\n"
            "برای انتشار همین متن دستور زیر را بفرست:\n"
            "/xapprove\n\n"
            "برای لغو:\n"
            "/xcancel\n\n"
            "⚠️ تا وقتی /xapprove را نفرستی، هیچ پستی منتشر نمی‌شود."
        )

    except Exception as error:

        app.logger.exception(
            "X post generation failed"
        )

        send(
            chat_id,
            "❌ ساخت پیش‌نویس ناموفق بود.\n"
            "نوع خطا: "
            + type(error).__name__
        )


def handle_xapprove(chat_id, platform, send, typing):

    if not X_CONFIGURED:

        send(
            chat_id,
            "⚠️ تنظیمات X کامل نیست."
        )

        return

    pending = x_get_pending_post(
        platform,
        chat_id
    )

    if not pending:

        send(
            chat_id,
            "📝 پیش‌نویس آماده انتشاری وجود ندارد.\n"
            "ابتدا از /xpost استفاده کن."
        )

        return

    try:

        typing(chat_id)

        result = x_publish_post(
            pending["post_text"]
        )

        tweet_id = result.get("id")

        if not tweet_id:

            raise RuntimeError(
                "X did not return a post ID"
            )

        try:

            x_update_pending_post(
                pending["id"],
                "published"
            )

        except Exception:

            app.logger.exception(
                "Post published but pending status update failed"
            )

            send(
                chat_id,
                "⚠️ پست در X منتشر شد، اما وضعیت پیش‌نویس "
                "در Supabase به‌روزرسانی نشد.\n"
                "برای جلوگیری از انتشار تکراری، دوباره "
                "/xapprove را اجرا نکن."
            )

            return

        tokens = x_get_saved_tokens() or {}

        username = tokens.get("username", "")

        post_url = (
            "https://x.com/"
            + username
            + "/status/"
            + str(tweet_id)
            if username else
            "https://x.com/i/web/status/"
            + str(tweet_id)
        )

        send(
            chat_id,
            "✅ پست با موفقیت در X منتشر شد!\n\n"
            + post_url
        )

    except Exception as error:

        app.logger.exception(
            "X post approval/publishing failed"
        )

        send(
            chat_id,
            "❌ انتشار پست انجام نشد.\n"
            "نوع خطا: "
            + str(error)
        )


def handle_xcancel(chat_id, platform, send):

    pending = x_get_pending_post(
        platform,
        chat_id
    )

    if not pending:

        send(
            chat_id,
            "پیش‌نویس فعالی برای لغو وجود ندارد."
        )

        return

    try:

        x_update_pending_post(
            pending["id"],
            "cancelled"
        )

        send(
            chat_id,
            "🗑 پیش‌نویس با موفقیت لغو شد."
        )

    except Exception as error:

        app.logger.exception(
            "Could not cancel X pending post"
        )

        send(
            chat_id,
            "❌ لغو پیش‌نویس ناموفق بود.\n"
            "نوع خطا: "
            + type(error).__name__
        )


# ==========================================
# X CALLBACK
# ==========================================

@app.route("/x/callback", methods=["GET"])
def x_callback():

    if not X_CONFIGURED:

        return (
            "تنظیمات اتصال X کامل نیست. "
            "لطفاً تنظیمات سرور را بررسی کنید.",
            503
        )

    error = request.args.get("error")

    if error:

        return (
            "اتصال حساب X لغو شد یا با خطا مواجه شد. "
            "به ربات برگرد و دوباره دستور /xconnect را اجرا کن.",
            400
        )

    code = request.args.get("code", "")
    state = request.args.get("state", "")

    if not code or not state:

        return (
            "اطلاعات بازگشتی از X کامل نیست.",
            400
        )

    if len(code) > 4096 or len(state) > 256:

        return (
            "درخواست نامعتبر است.",
            400
        )

    try:

        saved_state = x_get_oauth_state(state)

        if not saved_state:

            return (
                "درخواست اتصال معتبر نیست یا منقضی شده است. "
                "به ربات برگرد و /xconnect را دوباره اجرا کن.",
                400
            )

        x_delete_oauth_state(state)

        expiry = datetime.fromisoformat(
            saved_state["expires_at"].replace("Z", "+00:00")
        )

        if expiry <= datetime.now(timezone.utc):

            return (
                "مهلت اتصال تمام شده است. "
                "دوباره /xconnect را اجرا کن.",
                400
            )

        token_data = x_exchange_code(
            code,
            saved_state["code_verifier"]
        )

        if not token_data.get("access_token"):

            raise RuntimeError(
                "X did not return an access token"
            )

        user_data = x_get_user(
            token_data["access_token"]
        )

        x_save_tokens(
            token_data,
            user_data
        )

        username = (
            user_data.get("data") or {}
        ).get("username", "")

        return (
            "<html><meta charset='utf-8'>"
            "<body style='font-family:sans-serif;"
            "text-align:center;padding:40px;direction:rtl'>"
            "<h2>✅ حساب X با موفقیت متصل شد</h2>"
            "<p>نام کاربری: @"
            + str(username)
            + "</p>"
            "<p>اکنون می‌توانی به ربات برگردی و دستور "
            "<b>/xstatus</b> را اجرا کنی.</p>"
            "</body></html>"
        )

    except Exception as error:

        app.logger.exception(
            "X OAuth callback failed"
        )

        return (
            "اتصال حساب X ناموفق بود. "
            "لطفاً به ربات برگرد و دوباره تلاش کن. "
            "نوع خطا: "
            + type(error).__name__,
            500
        )


# ==========================================
# GROQ AI
# ==========================================

def get_client():

    key = os.environ.get("GROQ_API_KEY")

    if not key:
        raise RuntimeError("GROQ_API_KEY is not configured")

    return OpenAI(
        api_key=key,
        base_url="https://api.groq.com/openai/v1",
        timeout=45.0,
        max_retries=0
    )


def is_rate_limit_error(error):

    s = str(error).lower()

    return (
        "429" in s
        or "rate limit" in s
        or "tokens per minute" in s
    )


def get_wait_seconds(error):

    m = re.search(
        r"try again in ([0-9.]+)s",
        str(error),
        re.I
    )

    return (
        min(max(float(m.group(1)) + 2, 5), 65)
        if m else 22
    )


def call_agent(
    client,
    agent,
    message,
    max_tokens=400,
    platform=None,
    chat_id=None
):

    if agent not in AGENTS:
        raise ValueError("Unknown agent")

    context = memory_context(platform, chat_id)

    system_prompt = (
        AGENTS[agent]
        + "\n\nOpportunity AI memory and context:\n"
        + (context or "No saved memory yet.")
        + """

Rules:

Respond in the user's language.

Be concise.

Never invent facts or claim external actions.

Never execute financial transactions.

Never publish without approval.
"""
    )

    for attempt in range(2):

        try:

            response = client.chat.completions.create(
                model=MODEL,
                messages=[
                    {
                        "role": "system",
                        "content": system_prompt
                    },
                    {
                        "role": "user",
                        "content": message
                    }
                ],
                max_completion_tokens=max_tokens,
                reasoning_effort="low",
                include_reasoning=False
            )

            if not response.choices:
                raise RuntimeError(
                    "Groq returned no completion choices"
                )

            choice = response.choices[0]

            answer = choice.message.content

            if isinstance(answer, list):
                answer = "".join(
                    item.get("text", "")
                    for item in answer
                    if isinstance(item, dict)
                )

            if not isinstance(answer, str):
                answer = ""

            answer = answer.strip()

            if not answer:
                usage = getattr(response, "usage", None)

                completion_tokens = (
                    getattr(usage, "completion_tokens", None)
                    if usage else None
                )

                app.logger.warning(
                    "Groq returned empty content: agent=%s finish_reason=%s completion_tokens=%s",
                    agent,
                    choice.finish_reason,
                    completion_tokens
                )

            return answer

        except Exception as error:

            if is_rate_limit_error(error) and attempt == 0:

                wait = get_wait_seconds(error)

                app.logger.warning(
                    "Groq rate limit; waiting %.1f seconds",
                    wait
                )

                time.sleep(wait)
                continue

            raise

    return ""

        except Exception as error:

            if is_rate_limit_error(error) and attempt == 0:

                wait = get_wait_seconds(error)

                app.logger.warning(
                    "Groq rate limit; waiting %.1f seconds",
                    wait
                )

                time.sleep(wait)
                continue

            raise

    return ""


# ==========================================
# AGENT SELECTION
# ==========================================

def select_agents(message):

    text = message.lower()

    keywords = {

        "Trading AI": [
            "طلا", "فارکس", "ترید", "معامله",
            "ارز", "کریپتو", "بیت کوین",
            "gold", "forex", "trading", "crypto"
        ],

        "News AI": [
            "خبر", "اخبار", "اقتصاد جهانی",
            "تحریم", "فدرال رزرو",
            "news", "economic"
        ],

        "Twitter AI": [
            "توییتر", "ایکس", "پست",
            "تولید محتوا", "شبکه اجتماعی",
            "twitter", "social media"
        ],

        "Marketing AI": [
            "بازاریابی", "تبلیغات", "مشتری",
            "جذب مشتری", "فروش",
            "marketing", "advertising", "customer"
        ],

        "Affiliate AI": [
            "افیلیت", "همکاری در فروش",
            "پورسانت", "لینک همکاری",
            "affiliate", "commission"
        ],

        "Developer AI": [
            "کدنویسی", "برنامه نویسی",
            "برنامه‌نویسی", "سرور", "باگ",
            "وب سایت", "ربات", "کد",
            "توسعه", "developer", "software",
            "server", "website", "code"
        ],

        "Business AI": [
            "کسب و کار", "کسب‌وکار",
            "درآمد", "سرمایه", "ایده",
            "بیزینس", "مشتری", "business",
            "revenue", "startup"
        ]

    }

    selected = [
        agent
        for agent, terms in keywords.items()
        if any(term in text for term in terms)
    ]

    return (
        selected or ["Business AI", "Marketing AI"]
    )[:MAX_ORCHESTRATED_AGENTS]


# ==========================================
# TEAM ORCHESTRATOR
# ==========================================

def run_orchestrator(message, platform=None, chat_id=None):

    client = get_client()

    selected = select_agents(message)

    results = {}

    for agent in selected:

        try:

            results[agent] = (
                call_agent(
                    client,
                    agent,
                    message,
                    400,
                    platform,
                    chat_id
                )
                or "پاسخ متنی دریافت نشد."
            )

        except Exception as error:

            app.logger.exception(
                "Agent %s failed",
                agent
            )

            results[agent] = (
                "خطا در دریافت پاسخ: "
                + type(error).__name__
            )

    prompt = f"""

You are the Master AI of Opportunity AI.

User request:
{message}

Selected agents:
{json.dumps(selected, ensure_ascii=False)}

Agent responses:
{json.dumps(results, ensure_ascii=False)}

Prepare a concise useful Persian report with:

Main findings

Agreements and disagreements

Risks

Practical recommendation

Missing information

Do not invent facts.
Do not guarantee financial results.
Do not claim external actions.
Explicitly identify failed agents.
"""

    try:

        final = call_agent(
            client,
            "Master AI",
            prompt,
            600,
            platform,
            chat_id
        )

        if not final:
            raise ValueError("Empty Master response")

    except Exception as error:

        app.logger.exception(
            "Master synthesis failed"
        )

        final = (
            "گزارش نهایی Master AI تولید نشد. "
            "پاسخ ایجنت‌ها جداگانه آمده است. خطا: "
            + type(error).__name__
        )

    return {
        "project": PROJECT,
        "selected_agents": selected,
        "selection_reason": (
            "انتخاب ایجنت‌ها با سیستم داخلی برنامه انجام شد."
        ),
        "plan_source": "local_selection",
        "agent_responses": results,
        "final_answer": final,
        "status": "success"
}
    # ==========================================
# OWNER ACCESS CONTROL
# ==========================================

def is_authorized_message(message, platform):

    if not PRIVATE_MODE:
        return True

    sender = message.get("from") or {}
    sender_id = sender.get("id")

    chat = message.get("chat") or {}
    chat_type = chat.get("type")

    if platform == "telegram":
        allowed_id = OWNER_TELEGRAM_ID

    elif platform == "bale":
        allowed_id = OWNER_BALE_ID

    else:
        allowed_id = ""

    if not allowed_id:
        app.logger.warning(
            "Private mode: owner ID not configured for %s",
            platform
        )
        return False

    if sender_id is None:
        return False

    if str(sender_id) != allowed_id:
        return False

    if chat_type and chat_type != "private":
        return False

    return True


# ==========================================
# TELEGRAM API
# ==========================================

def telegram_api(method, payload):

    if not TELEGRAM_BOT_TOKEN:
        raise RuntimeError("Telegram token is missing")

    url = (
        f"https://api.telegram.org/"
        f"bot{TELEGRAM_BOT_TOKEN}/{method}"
    )

    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode(),
        headers={
            "Content-Type": "application/json"
        },
        method="POST"
    )

    with urllib.request.urlopen(req, timeout=20) as response:
        return json.loads(
            response.read().decode()
        )


def telegram_send_message(chat_id, text):

    text = text or "پاسخی دریافت نشد."

    for i in range(0, len(text), 3900):

        telegram_api(
            "sendMessage",
            {
                "chat_id": chat_id,
                "text": text[i:i + 3900]
            }
        )


def telegram_typing(chat_id):

    try:

        telegram_api(
            "sendChatAction",
            {
                "chat_id": chat_id,
                "action": "typing"
            }
        )

    except Exception:

        app.logger.warning(
            "Telegram typing indicator failed"
        )


TELEGRAM_COMMANDS = {

    "/master": "Master AI",
    "/business": "Business AI",
    "/trading": "Trading AI",
    "/news": "News AI",
    "/twitter": "Twitter AI",
    "/marketing": "Marketing AI",
    "/affiliate": "Affiliate AI",
    "/developer": "Developer AI"

}


# ==========================================
# HELP
# ==========================================

def help_text(platform):

    return """🤖 به Opportunity AI خوش آمدی!

دستورات اصلی:

/start - شروع
/help - راهنما
/agents - نمایش ایجنت‌ها
/team - همکاری تیمی

حافظه پروژه:

/remember متن - ذخیره در حافظه مشترک
/memories - نمایش حافظه‌ها

اتصال و انتشار در X:

/xconnect - اتصال حساب X
/xstatus - بررسی اتصال X
/xpost موضوع - ساخت پیش‌نویس پست
/xapprove - تأیید و انتشار پست
/xcancel - لغو پیش‌نویس

ایجنت‌ها:

/master - Master AI
/business - Business AI
/trading - Trading AI
/news - News AI
/twitter - Twitter AI
/marketing - Marketing AI
/affiliate - Affiliate AI
/developer - Developer AI

نمونه:

/trading تحلیل وضعیت طلا را انجام بده

/team برای جذب اولین مشتری برنامه بده

/xpost درباره فرصت‌های هوش مصنوعی یک پست جذاب بنویس

نکته:
هیچ پستی بدون دستور صریح /xapprove منتشر نمی‌شود.
"""


# ==========================================
# SHARED MESSAGE PROCESSOR
# ==========================================

def process_message(message, send, typing, platform):

    chat_id = (message.get("chat") or {}).get("id")

    incoming = message.get("text", "")

    if chat_id is None or not isinstance(incoming, str):
        return

    # SECURITY CHECK

    if not is_authorized_message(message, platform):

        sender = message.get("from") or {}

        app.logger.warning(
            "Unauthorized message blocked: platform=%s sender_id=%s",
            platform,
            sender.get("id")
        )

        return

    incoming = incoming.strip()

    if not incoming:
        return

    if len(incoming) > MAX_MESSAGE_LENGTH:

        send(
            chat_id,
            "پیام شما بیش از حد طولانی است. لطفاً کوتاه‌تر ارسال کنید."
        )

        return

    parts = incoming.split(maxsplit=1)

    command = parts[0].split("@")[0].lower()

    user_text = (
        parts[1].strip()
        if len(parts) > 1 else ""
    )

    # START / HELP

    if command in ("/start", "/help"):

        send(chat_id, help_text(platform))
        return

    # ======================================
    # X CONNECT
    # ======================================

    if command == "/xconnect":

        if not X_CONFIGURED:

            send(
                chat_id,
                "⚠️ تنظیمات X یا Supabase کامل نیست.\n"
                "متغیرهای X_CLIENT_ID و X_CLIENT_SECRET "
                "و تنظیمات Supabase را بررسی کن."
            )

            return

        try:

            typing(chat_id)

            authorization_url = x_create_authorization_url()

            send(
                chat_id,
                "🔐 برای اتصال حساب X روی لینک زیر بزن:\n\n"
                + authorization_url
                + "\n\n"
                "در صفحه X وارد حساب خودت شو و دسترسی‌ها را تأیید کن.\n"
                "بعد از اتصال به این ربات برگرد و /xstatus را بفرست."
            )

        except Exception as error:

            app.logger.exception(
                "Could not create X authorization URL"
            )

            send(
                chat_id,
                "❌ ساخت لینک اتصال X ناموفق بود.\n"
                "خطا: " + type(error).__name__
            )

        return

    # ======================================
    # X STATUS
    # ======================================

    if command == "/xstatus":

        status = x_connection_status()

        if not status.get("configured"):

            send(
                chat_id,
                "⚠️ تنظیمات اتصال X کامل نیست."
            )

        elif status.get("connected"):

            send(
                chat_id,
                "✅ حساب X متصل است.\n\n"
                "نام کاربری: @"
                + str(status.get("username", ""))
                + "\nشناسه: "
                + str(status.get("user_id", ""))
            )

        else:

            send(
                chat_id,
                "🔴 هنوز حساب X متصل نشده است.\n\n"
                "برای اتصال دستور زیر را بفرست:\n"
                "/xconnect"
            )

        return

    # ======================================
    # X POST GENERATION
    # ======================================

    if command == "/xpost":

        if not user_text:

            send(
                chat_id,
                "برای ساخت پست، موضوع را بعد از دستور بنویس.\n\n"
                "مثال:\n"
                "/xpost درباره فرصت‌های هوش مصنوعی بنویس"
            )

            return

        try:

            handle_xpost(
                chat_id,
                user_text,
                platform,
                send,
                typing
            )

        except Exception as error:

            app.logger.exception(
                "X post generation command failed"
            )

            send(
                chat_id,
                "❌ ساخت پیش‌نویس ناموفق بود.\n"
                "نوع خطا: " + type(error).__name__
            )

        return

    # ======================================
    # X POST APPROVAL
    # ======================================

    if command == "/xapprove":

        try:

            handle_xapprove(
                chat_id,
                platform,
                send,
                typing
            )

        except Exception as error:

            app.logger.exception(
                "X post approval command failed"
            )

            send(
                chat_id,
                "❌ انتشار پست ناموفق بود.\n"
                "نوع خطا: " + type(error).__name__
            )

        return

    # ======================================
    # X POST CANCEL
    # ======================================

    if command == "/xcancel":

        try:

            handle_xcancel(
                chat_id,
                platform,
                send
            )

        except Exception as error:

            app.logger.exception(
                "X post cancellation failed"
            )

            send(
                chat_id,
                "❌ لغو پیش‌نویس ناموفق بود."
            )

        return

    # ======================================
    # AGENTS
    # ======================================

    if command == "/agents":

        send(
            chat_id,
            "🤖 ایجنت‌های فعال:\n\n"
            + "\n".join("• " + a for a in AGENTS)
        )

        return

    # ======================================
    # REMEMBER
    # ======================================

    if command == "/remember":

        if not user_text:

            send(
                chat_id,
                "بعد از /remember متن موردنظر را بنویس.\n"
                "مثال:\n"
                "/remember تمرکز پروژه روی شروع رایگان باشد."
            )

            return

        ok = save_shared_memory(
            user_text,
            "project",
            "User",
            4
        )

        send(
            chat_id,
            (
                "✅ در حافظه مشترک پروژه ذخیره شد."
                if ok else
                "⚠️ ذخیره انجام نشد. اتصال Supabase یا دسترسی جدول را بررسی می‌کنیم."
            )
        )

        return

    # ======================================
    # MEMORIES
    # ======================================

    if command == "/memories":

        memories = get_shared_memories(15)

        if not memories:

            send(
                chat_id,
                "🧠 هنوز حافظه مشترکی ذخیره نشده است."
            )

        else:

            send(
                chat_id,
                "🧠 حافظه‌های مشترک پروژه:\n\n"
                + "\n".join(
                    "• " + m.get("memory", "")
                    for m in memories
                )
            )

        return

    # ======================================
    # TEAM
    # ======================================

    if command == "/team":

        if not user_text:

            send(
                chat_id,
                "بعد از /team درخواستت را بنویس.\n"
                "مثال:\n"
                "/team برای جذب مشتری برنامه بده"
            )

            return

        typing(chat_id)

        save_message(
            platform,
            chat_id,
            "User",
            "user",
            user_text
        )

        result = run_orchestrator(
            user_text,
            platform,
            chat_id
        )

        output = (
            "📊 گزارش همکاری تیمی Opportunity AI\n\n"
        )

        for agent, answer in result["agent_responses"].items():

            output += (
                f"👤 {agent}\n"
                f"{answer}\n\n"
            )

            save_message(
                platform,
                chat_id,
                agent,
                "assistant",
                answer
            )

        output += (
            "🧠 گزارش نهایی Master AI\n\n"
            + result["final_answer"]
        )

        save_message(
            platform,
            chat_id,
            "Master AI",
            "assistant",
            result["final_answer"]
        )

        send(chat_id, output)

        return

    # ======================================
    # INDIVIDUAL AGENTS
    # ======================================

    if command in TELEGRAM_COMMANDS:

        if not user_text:

            send(
                chat_id,
                "بعد از دستور، درخواستت را بنویس.\n"
                "مثال:\n"
                + command + " سلام"
            )

            return

        typing(chat_id)

        agent = TELEGRAM_COMMANDS[command]

        save_message(
            platform,
            chat_id,
            "User",
            "user",
            user_text
        )

        answer = call_agent(
            get_client(),
            agent,
            user_text,
            700,
            platform,
            chat_id
        )

        save_message(
            platform,
            chat_id,
            agent,
            "assistant",
            answer
        )

        send(
            chat_id,
            "🤖 " + agent + "\n\n" + answer
        )

        return

    # ======================================
    # DEFAULT MASTER AI
    # ======================================

    typing(chat_id)

    save_message(
        platform,
        chat_id,
        "User",
        "user",
        incoming
    )

    answer = call_agent(
        get_client(),
        "Master AI",
        incoming,
        700,
        platform,
        chat_id
    )

    save_message(
        platform,
        chat_id,
        "Master AI",
        "assistant",
        answer
    )

    send(
        chat_id,
        "🧠 Master AI\n\n" + answer
    )


# ==========================================
# BALE API
# ==========================================

def bale_api(method, payload):

    if not BALE_BOT_TOKEN:
        raise RuntimeError("Bale token is missing")

    url = (
        f"https://tapi.bale.ai/"
        f"bot{BALE_BOT_TOKEN}/{method}"
    )

    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json"
        },
        method="POST"
    )

    with urllib.request.urlopen(req, timeout=25) as response:

        result = json.loads(
            response.read().decode("utf-8")
        )

    if not result.get("ok", False):

        raise RuntimeError(
            "Bale API returned an unsuccessful response"
        )

    return result


def bale_send_message(chat_id, text):

    text = text or "پاسخی دریافت نشد."

    for i in range(0, len(text), 3500):

        bale_api(
            "sendMessage",
            {
                "chat_id": chat_id,
                "text": text[i:i + 3500]
            }
        )


def bale_typing(chat_id):

    try:

        bale_api(
            "sendChatAction",
            {
                "chat_id": chat_id,
                "action": "typing"
            }
        )

    except Exception:
        pass


def process_bale_update(update):

    message = (
        update.get("message")
        if isinstance(update, dict)
        else None
    )

    if isinstance(message, dict):

        process_message(
            message,
            bale_send_message,
            bale_typing,
            "bale"
        )


# ==========================================
# BALE WEBHOOK
# ==========================================

@app.route(
    "/bale/webhook/<secret_path>",
    methods=["POST"]
)
def bale_webhook(secret_path):

    if not BALE_BOT_TOKEN or not BALE_WEBHOOK_PATH:

        return jsonify({
            "error": "Bale is not configured"
        }), 503

    if secret_path != BALE_WEBHOOK_PATH:

        return jsonify({
            "error": "Unauthorized"
        }), 403

    update = request.get_json(silent=True)

    if isinstance(update, dict):

        try:

            process_bale_update(update)

        except Exception:

            app.logger.exception(
                "Bale message processing failed"
            )

            message = update.get("message") or {}

            chat_id = (
                message.get("chat") or {}
            ).get("id")

            if chat_id is not None:

                try:

                    bale_send_message(
                        chat_id,
                        "⚠️ در پردازش درخواست خطایی رخ داد. لطفاً دوباره تلاش کن."
                    )

                except Exception:

                    app.logger.exception(
                        "Could not send Bale error message"
                    )

    return jsonify({"ok": True}), 200


def register_bale_webhook():

    if not BALE_BOT_TOKEN:

        app.logger.warning(
            "Bale token not configured; webhook registration skipped."
        )

        return

    try:

        result = bale_api(
            "setWebhook",
            {
                "url": (
                    f"{PUBLIC_URL}/bale/webhook/"
                    f"{BALE_WEBHOOK_PATH}"
                )
            }
        )

        app.logger.info(
            "Bale webhook registration result: %s",
            result.get("ok")
        )

    except Exception as error:

        app.logger.error(
            "Bale webhook registration error: %s",
            type(error).__name__
        )


# ==========================================
# TELEGRAM WEBHOOK
# ==========================================

@app.route(
    "/telegram/webhook",
    methods=["POST"]
)
def telegram_webhook():

    if not TELEGRAM_BOT_TOKEN:

        return jsonify({
            "error": "Telegram is not configured"
        }), 503

    received = request.headers.get(
        "X-Telegram-Bot-Api-Secret-Token",
        ""
    )

    if (
        not received
        or received != TELEGRAM_WEBHOOK_SECRET
    ):

        return jsonify({
            "error": "Unauthorized"
        }), 403

    update = request.get_json(silent=True)

    message = (
        update.get("message")
        if isinstance(update, dict)
        else None
    )

    if not isinstance(message, dict):

        return jsonify({"ok": True}), 200

    try:

        process_message(
            message,
            telegram_send_message,
            telegram_typing,
            "telegram"
        )

    except Exception:

        app.logger.exception(
            "Telegram message processing failed"
        )

        chat_id = (
            message.get("chat") or {}
        ).get("id")

        if chat_id is not None:

            try:

                telegram_send_message(
                    chat_id,
                    "⚠️ خطا در پردازش درخواست. لطفاً دوباره تلاش کن."
                )

            except Exception:

                app.logger.exception(
                    "Could not send Telegram error message"
                )

    return jsonify({"ok": True}), 200


def register_telegram_webhook():

    if not TELEGRAM_BOT_TOKEN:

        app.logger.warning(
            "Telegram token not configured; webhook registration skipped."
        )

        return

    try:

        result = telegram_api(
            "setWebhook",
            {
                "url": PUBLIC_URL + "/telegram/webhook",
                "secret_token": TELEGRAM_WEBHOOK_SECRET,
                "allowed_updates": ["message"]
            }
        )

        app.logger.info(
            "Telegram webhook registration result: %s",
            result.get("ok")
        )

    except Exception as error:

        app.logger.error(
            "Telegram webhook registration error: %s",
            type(error).__name__
        )


# ==========================================
# WEB APP
# ==========================================

@app.route("/", methods=["GET"])
def home():

    return render_template("index.html")


@app.route("/health", methods=["GET"])
def health():

    x_status = x_connection_status()

    return jsonify({

        "status": "healthy",
        "project": PROJECT,
        "ai_provider": AI_PROVIDER,
        "model": MODEL,
        "private_mode": PRIVATE_MODE,
        "telegram_configured": bool(TELEGRAM_BOT_TOKEN),
        "bale_configured": bool(BALE_BOT_TOKEN),
        "supabase_configured": SUPABASE_CONFIGURED,
        "x_configured": X_CONFIGURED,
        "x_connected": x_status.get("connected", False),
        "time": datetime.now(timezone.utc).isoformat()

    })


# ==========================================
# SUPABASE HEALTH CHECK
# ==========================================

@app.route("/memory/health", methods=["GET"])
def memory_health():

    if PRIVATE_MODE:

        return jsonify({
            "error": "Private mode is enabled"
        }), 403

    if not SUPABASE_CONFIGURED:

        return jsonify({
            "configured": False,
            "connected": False
        }), 503

    try:

        supabase_request(
            "GET",
            "shared_memories",
            params={
                "select": "id",
                "limit": "1"
            }
        )

        return jsonify({

            "configured": True,
            "connected": True,
            "shared_memory_table": "available"

        })

    except Exception as error:

        app.logger.exception(
            "Supabase connection error"
        )

        return jsonify({

            "configured": True,
            "connected": False,
            "error": type(error).__name__

        }), 503


# ==========================================
# AGENTS ROUTE
# ==========================================

@app.route("/agents", methods=["GET"])
def agents():

    return jsonify({

        "project": PROJECT,
        "agents": list(AGENTS.keys()),
        "count": len(AGENTS),
        "status": "ONLINE"

    })


# ==========================================
# PROJECT ROUTE
# ==========================================

@app.route("/project", methods=["GET"])
def project():

    if PRIVATE_MODE:

        return jsonify({
            "error": "Private mode is enabled"
        }), 403

    return jsonify({

        "project": PROJECT,
        "ai_provider": AI_PROVIDER,
        "model": MODEL,
        "agents": list(AGENTS.keys()),
        "memory": load_project_memory(),
        "status": "ONLINE"

    })


# ==========================================
# SINGLE AGENT API
# ==========================================

@app.route("/chat", methods=["POST"])
@require_public_access
def chat():

    data = request.get_json(silent=True)

    if not isinstance(data, dict):

        return jsonify({
            "error": "Invalid JSON"
        }), 400

    agent = data.get("agent")
    message = data.get("message")

    if not isinstance(agent, str) or agent not in AGENTS:

        return jsonify({

            "error": "Unknown agent",
            "available_agents": list(AGENTS)

        }), 400

    if not isinstance(message, str) or not message.strip():

        return jsonify({
            "error": "Message is required"
        }), 400

    message = message.strip()

    if len(message) > MAX_MESSAGE_LENGTH:

        return jsonify({
            "error": "Message is too long"
        }), 400

    try:

        answer = call_agent(
            get_client(),
            agent,
            message,
            700
        )

        return jsonify({

            "project": PROJECT,
            "agent": agent,
            "model": MODEL,
            "reply": answer,
            "status": "success"

        })

    except Exception:

        app.logger.exception(
            "Single agent request failed"
        )

        return jsonify({

            "error": "AI service is temporarily unavailable",
            "status": "error"

        }), 500


# ==========================================
# TEAM API
# ==========================================

@app.route("/orchestrate", methods=["POST"])
@require_public_access
def orchestrate():

    data = request.get_json(silent=True)

    if not isinstance(data, dict):

        return jsonify({
            "error": "Invalid JSON"
        }), 400

    message = data.get("message")

    if not isinstance(message, str) or not message.strip():

        return jsonify({
            "error": "Message is required"
        }), 400

    message = message.strip()

    if len(message) > MAX_MESSAGE_LENGTH:

        return jsonify({
            "error": "Message is too long"
        }), 400

    try:

        return jsonify(
            run_orchestrator(message)
        ), 200

    except Exception:

        app.logger.exception(
            "Orchestrator failed"
        )

        return jsonify({

            "error": "Team AI service is temporarily unavailable",
            "status": "error"

        }), 500


# ==========================================
# START WEBHOOKS
# ==========================================

register_telegram_webhook()
register_bale_webhook()


# ==========================================
# START APPLICATION
# ==========================================

if __name__ == "__main__":

    app.run(
        host="0.0.0.0",
        port=int(os.environ.get("PORT", 10000))
            )
