import os
import json
import logging
import time
import re
import hashlib
import urllib.request
import urllib.error

from datetime import datetime, timezone

from flask import Flask, jsonify, request, render_template
from openai import OpenAI


# ==========================================
# APP CONFIGURATION
# ==========================================

app = Flask(__name__)

logging.basicConfig(level=logging.INFO)

PROJECT = "Opportunity AI"
MODEL = "openai/gpt-oss-20b"
AI_PROVIDER = "Groq"

MAX_MESSAGE_LENGTH = 6000
MAX_ORCHESTRATED_AGENTS = 2

TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")

TELEGRAM_PUBLIC_URL = os.environ.get(
    "RENDER_EXTERNAL_URL",
    "https://opportunity-ai-tfgr.onrender.com"
).rstrip("/")

TELEGRAM_WEBHOOK_SECRET = (
    hashlib.sha256(
        (TELEGRAM_BOT_TOKEN + ":opportunity-ai-webhook").encode()
    ).hexdigest()
    if TELEGRAM_BOT_TOKEN
    else ""
)


# ==========================================
# AI AGENTS
# ==========================================

AGENTS = {

    "Master AI": """
You are the CEO and strategic manager of Opportunity AI.

Your responsibilities:
- Coordinate the AI team.
- Analyze business opportunities.
- Create practical strategies.
- Compare agent responses.
- Identify risks and limitations.
- Prioritize free solutions.
- Never invent facts.
- Never guarantee financial results.
- Never publish or spend money without approval.

Respond in Persian when the user writes in Persian.
Be concise, accurate and practical.
""",

    "Business AI": """
You are a professional business strategist.

Analyze:
- Business opportunities
- Revenue models
- Customer acquisition
- Costs and risks
- Competition
- Growth strategies

Prioritize free and low-cost methods.
Never guarantee revenue.
""",

    "Trading AI": """
You are a professional financial market analyst.

Analyze:
- Gold and XAUUSD
- Forex
- Cryptocurrency
- Technical analysis
- Fundamental analysis
- Market structure
- Risk management

Explain bullish and bearish scenarios.
Never guarantee profits.
Never execute trades.
""",

    "News AI": """
You are an international news and economic analyst.

Analyze:
- International news
- Economic developments
- Financial market implications
- Geopolitical risks

Never invent news.
Never claim to have searched the internet if no search occurred.
""",

    "Twitter AI": """
You are an expert in X (Twitter) and social media.

Your responsibilities:
- Create engaging posts.
- Develop content strategies.
- Improve audience growth.
- Suggest engagement methods.

Never publish without human approval.
""",

    "Marketing AI": """
You are a professional marketing strategist.

Analyze:
- Marketing opportunities
- Advertising strategies
- Target audiences
- Customer acquisition
- Conversion optimization

Prioritize free marketing methods.
Never invent campaign results.
""",

    "Affiliate AI": """
You are an affiliate marketing specialist.

Analyze:
- Affiliate opportunities
- Commission structures
- Referral strategies
- Product partnerships
- Promotional methods

Never invent commission rates.
""",

    "Developer AI": """
You are a senior software developer.

Your responsibilities:
- Review Python and Flask code.
- Find and fix bugs.
- Improve system architecture.
- Suggest reliable free infrastructure.
- Explain technical issues clearly.

Never claim code was tested or deployed unless it was.
"""
}


# ==========================================
# PROJECT MEMORY
# ==========================================

def load_project_memory():

    try:

        path = os.path.join(
            os.path.dirname(__file__),
            "project_memory.json"
        )

        with open(path, "r", encoding="utf-8") as file:

            memory = json.load(file)

        return memory

    except Exception:

        app.logger.warning("Project memory unavailable")

        return {}


def compact_memory():

    memory = load_project_memory()

    content = json.dumps(
        memory,
        ensure_ascii=False
    )

    return content[:2500]


# ==========================================
# GROQ CLIENT
# ==========================================

def get_client():

    api_key = os.environ.get("GROQ_API_KEY")

    if not api_key:

        raise RuntimeError(
            "GROQ_API_KEY is not configured"
        )

    return OpenAI(

        api_key=api_key,

        base_url="https://api.groq.com/openai/v1",

        timeout=45.0,

        max_retries=0

    )


# ==========================================
# RATE LIMIT HANDLING
# ==========================================

def is_rate_limit_error(error):

    error_text = str(error).lower()

    return (
        "429" in error_text
        or "rate limit" in error_text
        or "tokens per minute" in error_text
    )


def get_wait_seconds(error):

    error_text = str(error)

    match = re.search(
        r"try again in ([0-9.]+)s",
        error_text,
        re.IGNORECASE
    )

    if match:

        return min(
            max(float(match.group(1)) + 2, 5),
            65
        )

    return 22


# ==========================================
# AI CALL
# ==========================================

def call_agent(
    client,
    agent,
    message,
    max_tokens=400
):

    if agent not in AGENTS:

        raise ValueError("Unknown agent")

    system_prompt = (

        AGENTS[agent]

        + "\n\nProject memory:\n"

        + compact_memory()

        + "\n\nRules:"
        + "\n- Respond in the user's language."
        + "\n- Be concise."
        + "\n- Never invent facts."
        + "\n- Never claim external actions."
        + "\n- Never execute financial transactions."
        + "\n- Never publish without approval."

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

                max_completion_tokens=max_tokens

            )

            answer = response.choices[0].message.content

            if not answer:

                return ""

            return answer.strip()

        except Exception as error:

            if is_rate_limit_error(error) and attempt == 0:

                wait_time = get_wait_seconds(error)

                app.logger.warning(
                    "Groq rate limit reached. Waiting %.1f seconds.",
                    wait_time
                )

                time.sleep(wait_time)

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
            "بیزینس", "مشتری",
            "business", "revenue", "startup"
        ]

    }

    selected = []

    for agent, terms in keywords.items():

        if any(term in text for term in terms):

            selected.append(agent)

    if not selected:

        selected = [
            "Business AI",
            "Marketing AI"
        ]

    return selected[:MAX_ORCHESTRATED_AGENTS]


# ==========================================
# ORCHESTRATOR
# ==========================================

def run_orchestrator(message):

    client = get_client()

    selected_agents = select_agents(message)

    selection_reason = (
        "ایجنت‌ها بر اساس موضوع درخواست "
        "با سیستم انتخاب داخلی برنامه انتخاب شدند."
    )

    results = {}

    for agent in selected_agents:

        try:

            results[agent] = call_agent(

                client,

                agent,

                message,

                max_tokens=400

            )

            if not results[agent]:

                results[agent] = "پاسخ متنی دریافت نشد."

        except Exception as error:

            app.logger.exception(
                "Agent %s failed",
                agent
            )

            results[agent] = (
                "خطا در دریافت پاسخ: "
                + type(error).__name__
            )

    synthesis_prompt = f"""
You are the Master AI of Opportunity AI.

User request:

{message}

Selected agents:

{json.dumps(selected_agents, ensure_ascii=False)}

Agent responses:

{json.dumps(results, ensure_ascii=False)}

Prepare a concise but useful Persian report.

Include:

1. Main findings.
2. Agreements and disagreements.
3. Risks and limitations.
4. Practical recommendation.
5. Missing information.

Rules:

- Do not invent facts.
- Separate assumptions from facts.
- Do not guarantee financial results.
- Do not claim external actions were completed.
- Mention failed agents.
"""

    try:

        final_answer = call_agent(

            client,

            "Master AI",

            synthesis_prompt,

            max_tokens=600

        )

        if not final_answer:

            raise ValueError("Empty Master response")

    except Exception as error:

        app.logger.exception(
            "Master synthesis failed"
        )

        final_answer = (
            "گزارش نهایی Master AI تولید نشد. "
            "پاسخ ایجنت‌ها در بخش‌های جداگانه قابل مشاهده است. "
            "خطا: "
            + type(error).__name__
        )

    return {

        "project": PROJECT,

        "selected_agents": selected_agents,

        "selection_reason": selection_reason,

        "plan_source": "local_selection",

        "agent_responses": results,

        "final_answer": final_answer,

        "status": "success"

    }


# ==========================================
# TELEGRAM API
# ==========================================

def telegram_api(method, payload):

    if not TELEGRAM_BOT_TOKEN:

        raise RuntimeError("Telegram token is missing")

    url = (
        "https://api.telegram.org/bot"
        + TELEGRAM_BOT_TOKEN
        + "/"
        + method
    )

    data = json.dumps(payload).encode("utf-8")

    req = urllib.request.Request(
        url,
        data=data,
        headers={
            "Content-Type": "application/json"
        },
        method="POST"
    )

    with urllib.request.urlopen(req, timeout=20) as response:

        return json.loads(
            response.read().decode("utf-8")
        )


def telegram_send_message(chat_id, text):

    if not text:

        text = "پاسخی دریافت نشد."

    # Telegram message limit is 4096 characters.
    # We use 3900 to leave a safe margin.

    chunks = [
        text[i:i + 3900]
        for i in range(0, len(text), 3900)
    ]

    for chunk in chunks:

        telegram_api(
            "sendMessage",
            {
                "chat_id": chat_id,
                "text": chunk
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


# ==========================================
# TELEGRAM COMMANDS
# ==========================================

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


def telegram_help_text():

    return """
🤖 به Opportunity AI خوش آمدی!

دستورات ربات:

/start - شروع ربات
/help - راهنمای ربات
/agents - نمایش ایجنت‌ها
/team - همکاری تیمی ایجنت‌ها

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

همچنین می‌توانی پیام عادی بفرستی تا Master AI پاسخ بدهد.

Opportunity AI
"""


def process_telegram_message(message):

    chat = message.get("chat", {})

    chat_id = chat.get("id")

    text = message.get("text", "")

    if not chat_id or not isinstance(text, str):

        return

    text = text.strip()

    if not text:

        return

    if len(text) > MAX_MESSAGE_LENGTH:

        telegram_send_message(
            chat_id,
            "پیام شما بیش از حد طولانی است. لطفاً پیام کوتاه‌تری ارسال کنید."
        )

        return

    parts = text.split(maxsplit=1)

    command = parts[0].split("@")[0].lower()

    user_message = parts[1].strip() if len(parts) > 1 else ""

    if command in ["/start", "/help"]:

        telegram_send_message(
            chat_id,
            telegram_help_text()
        )

        return

    if command == "/agents":

        agents_text = (
            "🤖 ایجنت‌های فعال Opportunity AI:\n\n"
            + "\n".join(
                "• " + agent
                for agent in AGENTS.keys()
            )
        )

        telegram_send_message(
            chat_id,
            agents_text
        )

        return

    if command == "/team":

        if not user_message:

            telegram_send_message(
                chat_id,
                "لطفاً بعد از دستور /team درخواستت را بنویس.\n\n"
                "مثال:\n/team برای جذب مشتری برنامه بده"
            )

            return

        telegram_typing(chat_id)

        result = run_orchestrator(user_message)

        output = "📊 گزارش همکاری تیمی Opportunity AI\n\n"

        for agent, answer in result["agent_responses"].items():

            output += (
                "👤 "
                + agent
                + "\n"
                + answer
                + "\n\n"
            )

        output += (
            "🧠 گزارش نهایی Master AI\n\n"
            + result["final_answer"]
        )

        telegram_send_message(
            chat_id,
            output
        )

        return

    if command in TELEGRAM_COMMANDS:

        agent = TELEGRAM_COMMANDS[command]

        if not user_message:

            telegram_send_message(
                chat_id,
                "لطفاً بعد از دستور، درخواستت را بنویس.\n\n"
                "مثال:\n"
                + command
                + " سلام، خودت را معرفی کن."
            )

            return

        telegram_typing(chat_id)

        client = get_client()

        answer = call_agent(
            client,
            agent,
            user_message,
            max_tokens=700
        )

        telegram_send_message(
            chat_id,
            "🤖 "
            + agent
            + "\n\n"
            + answer
        )

        return

    # Normal messages go to Master AI.

    telegram_typing(chat_id)

    client = get_client()

    answer = call_agent(
        client,
        "Master AI",
        text,
        max_tokens=700
    )

    telegram_send_message(
        chat_id,
        "🧠 Master AI\n\n"
        + answer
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

    received_secret = request.headers.get(
        "X-Telegram-Bot-Api-Secret-Token",
        ""
    )

    if not received_secret or received_secret != TELEGRAM_WEBHOOK_SECRET:

        return jsonify({
            "error": "Unauthorized"
        }), 403

    update = request.get_json(silent=True)

    if not isinstance(update, dict):

        return jsonify({
            "ok": True
        }), 200

    message = update.get("message")

    if not isinstance(message, dict):

        return jsonify({
            "ok": True
        }), 200

    try:

        process_telegram_message(message)

    except Exception as error:

        app.logger.exception(
            "Telegram message processing failed"
        )

        chat_id = message.get("chat", {}).get("id")

        if chat_id:

            try:

                telegram_send_message(
                    chat_id,
                    "⚠️ در پردازش درخواست خطایی رخ داد. لطفاً کمی بعد دوباره تلاش کن.\n\n"
                    + type(error).__name__
                )

            except Exception:

                app.logger.exception(
                    "Telegram error message could not be sent"
                )

    return jsonify({
        "ok": True
    }), 200


# ==========================================
# REGISTER TELEGRAM WEBHOOK
# ==========================================

def register_telegram_webhook():

    if not TELEGRAM_BOT_TOKEN:

        app.logger.warning(
            "Telegram token not configured. Webhook registration skipped."
        )

        return

    webhook_url = (
        TELEGRAM_PUBLIC_URL
        + "/telegram/webhook"
    )

    try:

        result = telegram_api(
            "setWebhook",
            {
                "url": webhook_url,
                "secret_token": TELEGRAM_WEBHOOK_SECRET,
                "allowed_updates": ["message"]
            }
        )

        if result.get("ok"):

            app.logger.info(
                "Telegram webhook registered successfully."
            )

        else:

            app.logger.error(
                "Telegram webhook registration failed."
            )

    except Exception as error:

        app.logger.error(
            "Telegram webhook registration error: %s",
            type(error).__name__
        )


# ==========================================
# HOME
# ==========================================

@app.route("/", methods=["GET"])
def home():

    return render_template("index.html")


# ==========================================
# HEALTH
# ==========================================

@app.route("/health", methods=["GET"])
def health():

    return jsonify({

        "status": "healthy",

        "project": PROJECT,

        "ai_provider": AI_PROVIDER,

        "model": MODEL,

        "telegram_configured": bool(
            TELEGRAM_BOT_TOKEN
        ),

        "time": datetime.now(
            timezone.utc
        ).isoformat()

    })


# ==========================================
# AGENTS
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
# PROJECT
# ==========================================

@app.route("/project", methods=["GET"])
def project():

    return jsonify({

        "project": PROJECT,

        "ai_provider": AI_PROVIDER,

        "model": MODEL,

        "agents": list(AGENTS.keys()),

        "memory": load_project_memory(),

        "status": "ONLINE"

    })


# ==========================================
# SINGLE AGENT CHAT
# ==========================================

@app.route("/chat", methods=["POST"])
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

            "available_agents": list(AGENTS.keys())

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

        client = get_client()

        answer = call_agent(

            client,

            agent,

            message,

            max_tokens=700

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
# TEAM ORCHESTRATION
# ==========================================

@app.route("/orchestrate", methods=["POST"])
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

        result = run_orchestrator(message)

        return jsonify(result), 200

    except Exception:

        app.logger.exception(
            "Orchestrator failed"
        )

        return jsonify({

            "error": "Team AI service is temporarily unavailable",

            "status": "error"

        }), 500


# ==========================================
# START SERVER
# ==========================================

register_telegram_webhook()


if __name__ == "__main__":

    app.run(

        host="0.0.0.0",

        port=int(
            os.environ.get("PORT", 10000)
        )

)
