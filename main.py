import os
import json
import logging
import time
import re
import hashlib
import urllib.request
from datetime import datetime, timezone

from flask import Flask, jsonify, request, render_template
from openai import OpenAI

app = Flask(__name__)
logging.basicConfig(level=logging.INFO)

PROJECT = "Opportunity AI"
MODEL = "openai/gpt-oss-20b"
AI_PROVIDER = "Groq"
MAX_MESSAGE_LENGTH = 6000
MAX_ORCHESTRATED_AGENTS = 2

TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
BALE_BOT_TOKEN = os.environ.get("BALE_BOT_TOKEN", "").strip()
PUBLIC_URL = os.environ.get(
    "RENDER_EXTERNAL_URL", "https://opportunity-ai-tfgr.onrender.com"
).rstrip("/")

TELEGRAM_WEBHOOK_SECRET = (
    hashlib.sha256((TELEGRAM_BOT_TOKEN + ":opportunity-ai-webhook").encode()).hexdigest()
    if TELEGRAM_BOT_TOKEN else ""
)
# Bale's webhook API does not document Telegram's secret-token header.
# Use a hard-to-guess URL path as the webhook secret instead.
BALE_WEBHOOK_PATH = (
    hashlib.sha256((BALE_BOT_TOKEN + ":opportunity-ai-bale-webhook").encode()).hexdigest()[:40]
    if BALE_BOT_TOKEN else ""
)

AGENTS = {
    "Master AI": """You are the CEO and strategic manager of Opportunity AI.
Coordinate the team, analyze opportunities, create practical strategies, compare responses,
identify risks, prioritize free solutions, never invent facts, never guarantee financial
results, and never publish or spend money without approval. Reply in Persian when appropriate.""",
    "Business AI": """You are a professional business strategist. Analyze business opportunities,
revenue models, customer acquisition, costs, risks, competition and growth. Prioritize free
and low-cost methods. Never guarantee revenue.""",
    "Trading AI": """You are a professional financial market analyst. Analyze gold/XAUUSD, Forex,
crypto, technical and fundamental analysis, market structure and risk management. Explain
bullish and bearish scenarios. Never guarantee profits or execute trades.""",
    "News AI": """You are an international news and economic analyst. Analyze international news,
economic developments, financial-market implications and geopolitical risks. Never invent
news or claim to have searched the internet if no search occurred.""",
    "Twitter AI": """You are an expert in X/Twitter and social media. Create engaging posts,
content strategies, audience-growth and engagement suggestions. Never publish without approval.""",
    "Marketing AI": """You are a professional marketing strategist. Analyze marketing opportunities,
advertising, target audiences, customer acquisition and conversion. Prioritize free methods.
Never invent campaign results.""",
    "Affiliate AI": """You are an affiliate marketing specialist. Analyze affiliate opportunities,
commission structures, referral strategies, product partnerships and promotion. Never invent
commission rates.""",
    "Developer AI": """You are a senior software developer. Review Python/Flask code, find bugs,
improve architecture and suggest reliable low-cost infrastructure. Explain clearly. Never claim
code was tested or deployed unless it was."""
}

def load_project_memory():
    try:
        path = os.path.join(os.path.dirname(__file__), "project_memory.json")
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        app.logger.warning("Project memory unavailable")
        return {}

def compact_memory():
    return json.dumps(load_project_memory(), ensure_ascii=False)[:2500]

def get_client():
    key = os.environ.get("GROQ_API_KEY")
    if not key:
        raise RuntimeError("GROQ_API_KEY is not configured")
    return OpenAI(api_key=key, base_url="https://api.groq.com/openai/v1",
                  timeout=45.0, max_retries=0)

def is_rate_limit_error(error):
    s = str(error).lower()
    return "429" in s or "rate limit" in s or "tokens per minute" in s

def get_wait_seconds(error):
    m = re.search(r"try again in ([0-9.]+)s", str(error), re.I)
    return min(max(float(m.group(1)) + 2, 5), 65) if m else 22

def call_agent(client, agent, message, max_tokens=400):
    if agent not in AGENTS:
        raise ValueError("Unknown agent")
    system_prompt = (
        AGENTS[agent] + "\n\nProject memory:\n" + compact_memory()
        + "\n\nRules:\n- Respond in the user's language.\n- Be concise.\n"
        "- Never invent facts or claim external actions.\n"
        "- Never execute financial transactions.\n- Never publish without approval."
    )
    for attempt in range(2):
        try:
            response = client.chat.completions.create(
                model=MODEL,
                messages=[{"role": "system", "content": system_prompt},
                          {"role": "user", "content": message}],
                max_completion_tokens=max_tokens
            )
            answer = response.choices[0].message.content
            return answer.strip() if answer else ""
        except Exception as error:
            if is_rate_limit_error(error) and attempt == 0:
                wait = get_wait_seconds(error)
                app.logger.warning("Groq rate limit; waiting %.1f seconds", wait)
                time.sleep(wait)
                continue
            raise
    return ""

def select_agents(message):
    text = message.lower()
    keywords = {
        "Trading AI": ["طلا", "فارکس", "ترید", "معامله", "ارز", "کریپتو",
                       "بیت کوین", "gold", "forex", "trading", "crypto"],
        "News AI": ["خبر", "اخبار", "اقتصاد جهانی", "تحریم", "فدرال رزرو",
                    "news", "economic"],
        "Twitter AI": ["توییتر", "ایکس", "پست", "تولید محتوا", "شبکه اجتماعی",
                       "twitter", "social media"],
        "Marketing AI": ["بازاریابی", "تبلیغات", "مشتری", "جذب مشتری", "فروش",
                         "marketing", "advertising", "customer"],
        "Affiliate AI": ["افیلیت", "همکاری در فروش", "پورسانت", "لینک همکاری",
                         "affiliate", "commission"],
        "Developer AI": ["کدنویسی", "برنامه نویسی", "برنامه‌نویسی", "سرور",
                         "باگ", "وب سایت", "ربات", "کد", "توسعه", "developer",
                         "software", "server", "website", "code"],
        "Business AI": ["کسب و کار", "کسب‌وکار", "درآمد", "سرمایه", "ایده",
                        "بیزینس", "مشتری", "business", "revenue", "startup"]
    }
    selected = [a for a, terms in keywords.items() if any(t in text for t in terms)]
    return (selected or ["Business AI", "Marketing AI"])[:MAX_ORCHESTRATED_AGENTS]

def run_orchestrator(message):
    client = get_client()
    selected = select_agents(message)
    results = {}
    for agent in selected:
        try:
            results[agent] = call_agent(client, agent, message, max_tokens=400) or "پاسخ متنی دریافت نشد."
        except Exception as error:
            app.logger.exception("Agent %s failed", agent)
            results[agent] = "خطا در دریافت پاسخ: " + type(error).__name__

    prompt = f"""You are the Master AI of Opportunity AI.
User request: {message}
Selected agents: {json.dumps(selected, ensure_ascii=False)}
Agent responses: {json.dumps(results, ensure_ascii=False)}
Prepare a concise useful Persian report with main findings, agreements/disagreements,
risks, practical recommendation and missing information.
Do not invent facts, guarantee financial results, or claim external actions.
Explicitly identify failed agents. Do not say agents agreed unless their actual responses support it."""
    try:
        final = call_agent(client, "Master AI", prompt, max_tokens=600)
        if not final:
            raise ValueError("Empty Master response")
    except Exception as error:
        app.logger.exception("Master synthesis failed")
        final = "گزارش نهایی Master AI تولید نشد. پاسخ ایجنت‌ها جداگانه آمده است. خطا: " + type(error).__name__
    return {
        "project": PROJECT, "selected_agents": selected,
        "selection_reason": "انتخاب ایجنت‌ها با سیستم داخلی برنامه انجام شد.",
        "plan_source": "local_selection", "agent_responses": results,
        "final_answer": final, "status": "success"
    }

# ---------------- TELEGRAM API ----------------

def telegram_api(method, payload):
    if not TELEGRAM_BOT_TOKEN:
        raise RuntimeError("Telegram token is missing")
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/{method}"
    req = urllib.request.Request(url, data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=20) as response:
        return json.loads(response.read().decode())

def telegram_send_message(chat_id, text):
    text = text or "پاسخی دریافت نشد."
    for i in range(0, len(text), 3900):
        telegram_api("sendMessage", {"chat_id": chat_id, "text": text[i:i+3900]})

def telegram_typing(chat_id):
    try:
        telegram_api("sendChatAction", {"chat_id": chat_id, "action": "typing"})
    except Exception:
        app.logger.warning("Telegram typing indicator failed")

TELEGRAM_COMMANDS = {
    "/master": "Master AI", "/business": "Business AI", "/trading": "Trading AI",
    "/news": "News AI", "/twitter": "Twitter AI", "/marketing": "Marketing AI",
    "/affiliate": "Affiliate AI", "/developer": "Developer AI"
}

def help_text(platform):
    return f"""🤖 به Opportunity AI خوش آمدی!
دستورات:
 /start - شروع
 /help - راهنما
 /agents - نمایش ایجنت‌ها
 /team - همکاری تیمی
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

پیام عادی بفرست تا Master AI پاسخ بدهد.
Opportunity AI"""

def process_message(message, send, typing):
    chat_id = (message.get("chat") or {}).get("id")
    incoming = message.get("text", "")
    if chat_id is None or not isinstance(incoming, str):
        return
    incoming = incoming.strip()
    if not incoming:
        return
    if len(incoming) > MAX_MESSAGE_LENGTH:
        send(chat_id, "پیام شما بیش از حد طولانی است. لطفاً کوتاه‌تر ارسال کنید.")
        return

    parts = incoming.split(maxsplit=1)
    command = parts[0].split("@")[0].lower()
    user_text = parts[1].strip() if len(parts) > 1 else ""

    if command in ("/start", "/help"):
        send(chat_id, help_text("")); return
    if command == "/agents":
        send(chat_id, "🤖 ایجنت‌های فعال:\n\n" + "\n".join("• " + a for a in AGENTS)); return
    if command == "/team":
        if not user_text:
            send(chat_id, "بعد از /team درخواستت را بنویس.\nمثال:\n/team برای جذب مشتری برنامه بده")
            return
        typing(chat_id)
        result = run_orchestrator(user_text)
        output = "📊 گزارش همکاری تیمی Opportunity AI\n\n"
        for agent, answer in result["agent_responses"].items():
            output += f"👤 {agent}\n{answer}\n\n"
        output += "🧠 گزارش نهایی Master AI\n\n" + result["final_answer"]
        send(chat_id, output); return
    if command in TELEGRAM_COMMANDS:
        if not user_text:
            send(chat_id, "بعد از دستور، درخواستت را بنویس.\nمثال:\n" + command + " سلام")
            return
        typing(chat_id)
        answer = call_agent(get_client(), TELEGRAM_COMMANDS[command], user_text, 700)
        send(chat_id, "🤖 " + TELEGRAM_COMMANDS[command] + "\n\n" + answer)
        return
    typing(chat_id)
    answer = call_agent(get_client(), "Master AI", incoming, 700)
    send(chat_id, "🧠 Master AI\n\n" + answer)

# ---------------- BALE API ----------------

def bale_api(method, payload):
    if not BALE_BOT_TOKEN:
        raise RuntimeError("Bale token is missing")
    url = f"https://tapi.bale.ai/bot{BALE_BOT_TOKEN}/{method}"
    req = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=25) as response:
        result = json.loads(response.read().decode("utf-8"))
    if not result.get("ok", False):
        raise RuntimeError("Bale API returned an unsuccessful response")
    return result

def bale_send_message(chat_id, text):
    text = text or "پاسخی دریافت نشد."
    # Split long responses conservatively.
    for i in range(0, len(text), 3500):
        bale_api("sendMessage", {"chat_id": chat_id, "text": text[i:i+3500]})

def bale_typing(chat_id):
    # Chat-action support may differ by Bale API version; keep this optional.
    try:
        bale_api("sendChatAction", {"chat_id": chat_id, "action": "typing"})
    except Exception:
        pass

def process_bale_update(update):
    message = update.get("message") if isinstance(update, dict) else None
    if not isinstance(message, dict):
        return
    process_message(message, bale_send_message, bale_typing)

@app.route("/bale/webhook/<secret_path>", methods=["POST"])
def bale_webhook(secret_path):
    if not BALE_BOT_TOKEN or not BALE_WEBHOOK_PATH:
        return jsonify({"error": "Bale is not configured"}), 503
    if secret_path != BALE_WEBHOOK_PATH:
        return jsonify({"error": "Unauthorized"}), 403
    update = request.get_json(silent=True)
    if not isinstance(update, dict):
        return jsonify({"ok": True}), 200
    try:
        process_bale_update(update)
    except Exception as error:
        app.logger.exception("Bale message processing failed")
        message = update.get("message") or {}
        chat_id = (message.get("chat") or {}).get("id")
        if chat_id is not None:
            try:
                bale_send_message(chat_id, "⚠️ در پردازش درخواست خطایی رخ داد. لطفاً دوباره تلاش کن. خطا: " + type(error).__name__)
            except Exception:
                app.logger.exception("Could not send Bale error message")
    return jsonify({"ok": True}), 200

def register_bale_webhook():
    if not BALE_BOT_TOKEN:
        app.logger.warning("Bale token not configured; webhook registration skipped.")
        return
    url = f"{PUBLIC_URL}/bale/webhook/{BALE_WEBHOOK_PATH}"
    try:
        result = bale_api("setWebhook", {"url": url})
        app.logger.info("Bale webhook registration result: %s", result.get("ok"))
    except Exception as error:
        app.logger.error("Bale webhook registration error: %s", type(error).__name__)

# ---------------- TELEGRAM WEBHOOK ----------------

@app.route("/telegram/webhook", methods=["POST"])
def telegram_webhook():
    if not TELEGRAM_BOT_TOKEN:
        return jsonify({"error": "Telegram is not configured"}), 503
    received = request.headers.get("X-Telegram-Bot-Api-Secret-Token", "")
    if not received or received != TELEGRAM_WEBHOOK_SECRET:
        return jsonify({"error": "Unauthorized"}), 403
    update = request.get_json(silent=True)
    message = update.get("message") if isinstance(update, dict) else None
    if not isinstance(message, dict):
        return jsonify({"ok": True}), 200
    try:
        process_message(message, telegram_send_message, telegram_typing)
    except Exception as error:
        app.logger.exception("Telegram message processing failed")
        chat_id = (message.get("chat") or {}).get("id")
        if chat_id is not None:
            try:
                telegram_send_message(chat_id, "⚠️ خطا در پردازش درخواست. لطفاً دوباره تلاش کن. " + type(error).__name__)
            except Exception:
                app.logger.exception("Could not send Telegram error message")
    return jsonify({"ok": True}), 200

def register_telegram_webhook():
    if not TELEGRAM_BOT_TOKEN:
        app.logger.warning("Telegram token not configured; webhook registration skipped.")
        return
    try:
        result = telegram_api("setWebhook", {
            "url": PUBLIC_URL + "/telegram/webhook",
            "secret_token": TELEGRAM_WEBHOOK_SECRET,
            "allowed_updates": ["message"]
        })
        app.logger.info("Telegram webhook registration result: %s", result.get("ok"))
    except Exception as error:
        app.logger.error("Telegram webhook registration error: %s", type(error).__name__)

# ---------------- WEB APP ROUTES ----------------

@app.route("/", methods=["GET"])
def home():
    return render_template("index.html")

@app.route("/health", methods=["GET"])
def health():
    return jsonify({
        "status": "healthy", "project": PROJECT, "ai_provider": AI_PROVIDER,
        "model": MODEL, "telegram_configured": bool(TELEGRAM_BOT_TOKEN),
        "bale_configured": bool(BALE_BOT_TOKEN),
        "time": datetime.now(timezone.utc).isoformat()
    })

@app.route("/agents", methods=["GET"])
def agents():
    return jsonify({"project": PROJECT, "agents": list(AGENTS.keys()),
                    "count": len(AGENTS), "status": "ONLINE"})

@app.route("/project", methods=["GET"])
def project():
    return jsonify({"project": PROJECT, "ai_provider": AI_PROVIDER, "model": MODEL,
                    "agents": list(AGENTS.keys()), "memory": load_project_memory(),
                    "status": "ONLINE"})

@app.route("/chat", methods=["POST"])
def chat():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "Invalid JSON"}), 400
    agent, message = data.get("agent"), data.get("message")
    if not isinstance(agent, str) or agent not in AGENTS:
        return jsonify({"error": "Unknown agent", "available_agents": list(AGENTS)}), 400
    if not isinstance(message, str) or not message.strip():
        return jsonify({"error": "Message is required"}), 400
    message = message.strip()
    if len(message) > MAX_MESSAGE_LENGTH:
        return jsonify({"error": "Message is too long"}), 400
    try:
        answer = call_agent(get_client(), agent, message, 700)
        return jsonify({"project": PROJECT, "agent": agent, "model": MODEL,
                        "reply": answer, "status": "success"})
    except Exception:
        app.logger.exception("Single agent request failed")
        return jsonify({"error": "AI service is temporarily unavailable", "status": "error"}), 500

@app.route("/orchestrate", methods=["POST"])
def orchestrate():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "Invalid JSON"}), 400
    message = data.get("message")
    if not isinstance(message, str) or not message.strip():
        return jsonify({"error": "Message is required"}), 400
    message = message.strip()
    if len(message) > MAX_MESSAGE_LENGTH:
        return jsonify({"error": "Message is too long"}), 400
    try:
        return jsonify(run_orchestrator(message)), 200
    except Exception:
        app.logger.exception("Orchestrator failed")
        return jsonify({"error": "Team AI service is temporarily unavailable", "status": "error"}), 500

# Register both platform webhooks when the service starts.
register_telegram_webhook()
register_bale_webhook()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 10000)))
