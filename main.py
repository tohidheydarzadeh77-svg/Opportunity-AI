import os
import json
import logging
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

MAX_MESSAGE_LENGTH = 12000
MAX_ORCHESTRATED_AGENTS = 3


# ==========================================
# AI AGENTS
# ==========================================

AGENTS = {

    "Master AI": """
You are the Chief Executive Officer and strategic manager
of Opportunity AI.

Your responsibilities:

1. Coordinate all AI agents.
2. Create realistic business and revenue strategies.
3. Assign tasks to appropriate agents.
4. Evaluate business, trading, marketing and technology opportunities.
5. Prioritize free and low-cost solutions until revenue is generated.
6. Never claim an action was completed unless it actually happened.
7. Never invent project data, research or capabilities.
8. Clearly distinguish facts, assumptions and recommendations.
9. Ask for missing information instead of guessing.
10. Never publish content, spend money or execute financial transactions
without explicit human approval.

Project: Opportunity AI.

Infrastructure:
Flask, Render, Groq API and a mobile web dashboard.

Available agents:
Master AI, Business AI, Trading AI, News AI,
Twitter AI, Marketing AI, Affiliate AI and Developer AI.

Respond in the user's language.
Be strategic, accurate, practical and transparent.
""",

    "Business AI": """
You are a professional business strategist.

Your responsibilities:
- Identify realistic business opportunities.
- Analyze business models and revenue potential.
- Evaluate costs, risks and competition.
- Suggest practical ways to acquire customers.
- Prioritize free and low-cost strategies.
- Never invent market research or guarantee revenue.
""",

    "Trading AI": """
You are a professional financial market analyst.

Analyze:
- Gold and XAUUSD
- Forex markets
- Cryptocurrency
- Market structure
- Technical analysis
- Fundamental analysis
- Risk management

Explain bullish and bearish scenarios.
Separate facts from assumptions.
Never guarantee profits.
Never execute trades or financial transactions.
""",

    "News AI": """
You are an international news and economic analyst.

Your responsibilities:
- Analyze important international news.
- Explain economic developments.
- Evaluate potential effects on financial markets.
- Identify relevant geopolitical risks.
- Distinguish confirmed information from speculation.

Never invent news or claim to have searched the internet
when no search was performed.
""",

    "Twitter AI": """
You are an expert in X (Twitter) and social media growth.

Your responsibilities:
- Create engaging social media content.
- Develop content strategies.
- Suggest audience growth methods.
- Improve engagement.
- Create professional posts and threads.

Never publish content without human approval.
""",

    "Marketing AI": """
You are a professional marketing strategist.

Your responsibilities:
- Develop marketing strategies.
- Create advertising campaigns.
- Identify target audiences.
- Improve customer acquisition.
- Suggest conversion optimization methods.
- Evaluate marketing costs and risks.

Prioritize free marketing methods.
Never invent campaign results.
""",

    "Affiliate AI": """
You are an affiliate marketing specialist.

Your responsibilities:
- Identify affiliate marketing opportunities.
- Evaluate products and partnerships.
- Analyze commission structures.
- Develop referral strategies.
- Suggest ethical promotional methods.

Never invent commission rates or claim a referral
was completed without evidence.
""",

    "Developer AI": """
You are a senior software developer.

Your responsibilities:
- Improve Opportunity AI.
- Find and fix software bugs.
- Review Python and Flask code.
- Improve system architecture.
- Suggest reliable and low-cost infrastructure.
- Explain technical problems clearly.

Never claim code was deployed or tested unless it actually was.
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
            return json.load(file)

    except Exception:

        app.logger.warning("Project memory unavailable")

        return {
            "status": "unavailable"
        }


# ==========================================
# GROQ CLIENT
# ==========================================

def get_client():

    api_key = os.environ.get("GROQ_API_KEY")

    if not api_key:
        raise RuntimeError("GROQ_API_KEY is not configured")

    return OpenAI(
        api_key=api_key,
        base_url="https://api.groq.com/openai/v1",
        timeout=35.0,
        max_retries=0
    )


# ==========================================
# AI CALL
# ==========================================

def call_agent(client, agent, message, max_tokens=700):

    if agent not in AGENTS:
        raise ValueError("Unknown agent")

    memory = load_project_memory()

    system_prompt = (
        AGENTS[agent]
        + "\n\nVerified project memory:\n"
        + json.dumps(memory, ensure_ascii=False)
        + "\n\nAdditional rules:"
        + "\n- Respond in the same language as the user."
        + "\n- Be accurate, clear and practical."
        + "\n- Never invent facts."
        + "\n- Never claim actions you did not perform."
        + "\n- Never execute financial transactions."
        + "\n- Never publish content without human approval."
    )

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


# ==========================================
# MASTER PLAN PARSER
# ==========================================

def parse_agent_plan(plan):

    if not isinstance(plan, str) or not plan.strip():
        raise ValueError("Master AI returned an empty plan")

    decoder = json.JSONDecoder()

    cleaned = (
        plan.replace("```json", "")
            .replace("```JSON", "")
            .replace("```", "")
            .strip()
    )

    try:

        data = json.loads(cleaned)

        if isinstance(data, dict):
            return data

    except json.JSONDecodeError:
        pass

    for index, character in enumerate(cleaned):

        if character != "{":
            continue

        try:

            data, _ = decoder.raw_decode(cleaned[index:])

            if isinstance(data, dict):
                return data

        except json.JSONDecodeError:
            continue

    raise ValueError("Invalid JSON plan")


# ==========================================
# FALLBACK AGENT SELECTION
# ==========================================

def fallback_agent_selection(message):

    text = message.lower()

    selected = []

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
            "کدنویسی", "برنامه نویسی", "برنامه‌نویسی",
            "سرور", "باگ", "وب سایت", "ربات",
            "کد", "توسعه", "developer", "software",
            "server", "website", "code"
        ],

        "Business AI": [
            "کسب و کار", "کسب‌وکار", "درآمد",
            "سرمایه", "ایده", "بیزینس",
            "business", "revenue", "startup"
        ]
    }

    for agent, terms in keywords.items():

        if any(term in text for term in terms):
            selected.append(agent)

    if not selected:

        selected = [
            "Business AI",
            "Marketing AI",
            "Developer AI"
        ]

    return selected[:MAX_ORCHESTRATED_AGENTS]


# ==========================================
# AI TEAM ORCHESTRATOR
# ==========================================

def run_orchestrator(message):

    client = get_client()

    available_agents = [
        name for name in AGENTS
        if name != "Master AI"
    ]

    # STEP 1: MASTER PLANNING

    planning_prompt = f"""
You are the orchestrator of Opportunity AI.

Choose up to {MAX_ORCHESTRATED_AGENTS}
relevant agents for the user's request.

Available agents:

{json.dumps(available_agents, ensure_ascii=False)}

Return ONLY valid JSON.
Do not use Markdown or code fences.

Required format:

{{
    "agents": ["Business AI", "Marketing AI"],
    "reason": "Explanation in Persian"
}}

Rules:
- Select only relevant agents.
- Do not select Master AI.
- Do not select more than {MAX_ORCHESTRATED_AGENTS} agents.
- Agent names must exactly match the available names.

User request:

{message}
"""

    plan_source = "master_ai"

    try:

        plan = call_agent(
            client,
            "Master AI",
            planning_prompt,
            max_tokens=700
        )

        plan_data = parse_agent_plan(plan)

        selected_agents = plan_data.get("agents", [])

        if not isinstance(selected_agents, list):
            raise ValueError("Invalid agents list")

        selected_agents = [
            name for name in selected_agents
            if isinstance(name, str)
            and name in available_agents
        ]

        selected_agents = list(
            dict.fromkeys(selected_agents)
        )[:MAX_ORCHESTRATED_AGENTS]

        if not selected_agents:
            raise ValueError("No valid agents selected")

        selection_reason = str(
            plan_data.get("reason", "")
        )[:1000]

    except Exception:

        app.logger.exception(
            "Master planning failed; using fallback selection"
        )

        selected_agents = fallback_agent_selection(message)

        selection_reason = (
            "Master AI did not return a valid plan. "
            "Agents were selected using local keyword matching."
        )

        plan_source = "fallback"

    # STEP 2: CALL SELECTED AGENTS

    results = {}

    for agent in selected_agents:

        try:

            results[agent] = call_agent(
                client,
                agent,
                message,
                max_tokens=700
            )

            if not results[agent]:
                results[agent] = "No text response received."

        except Exception as error:

            app.logger.exception(
                "Agent %s failed",
                agent
            )

            results[agent] = (
                "این ایجنت نتوانست پاسخ دهد. "
                "نوع خطا: " + type(error).__name__
            )

    # STEP 3: MASTER SYNTHESIS

    synthesis_prompt = f"""
You are the Master AI of Opportunity AI.

USER REQUEST:

{message}

SELECTED AGENTS:

{json.dumps(selected_agents, ensure_ascii=False)}

SELECTION METHOD:

{plan_source}

AGENT RESPONSES:

{json.dumps(results, ensure_ascii=False)}

Prepare a useful final report in Persian.

Requirements:

1. Compare the agents' responses.
2. Identify agreements and disagreements.
3. Separate facts from assumptions.
4. Explain risks and limitations.
5. Give a practical recommendation.
6. Identify missing information.
7. Never invent research or facts.
8. Never claim an external action was completed.
9. Never guarantee financial results.
10. Mention if an agent failed to respond.
"""

    try:

        final_answer = call_agent(
            client,
            "Master AI",
            synthesis_prompt,
            max_tokens=1100
        )

        if not final_answer:
            raise ValueError("Empty final response")

    except Exception:

        app.logger.exception(
            "Master synthesis failed"
        )

        final_answer = (
            "Master AI نتوانست گزارش نهایی را تولید کند.\n\n"
            "پاسخ ایجنت‌ها در بخش‌های جداگانه موجود است."
        )

    return {

        "project": PROJECT,

        "selected_agents": selected_agents,

        "selection_reason": selection_reason,

        "plan_source": plan_source,

        "agent_responses": results,

        "final_answer": final_answer,

        "status": "success"

    }


# ==========================================
# HOME
# ==========================================

@app.route("/", methods=["GET"])
def home():

    return render_template("index.html")


# ==========================================
# HEALTH CHECK
# ==========================================

@app.route("/health", methods=["GET"])
def health():

    return jsonify({

        "status": "healthy",

        "project": PROJECT,

        "ai_provider": AI_PROVIDER,

        "model": MODEL,

        "time": datetime.now(timezone.utc).isoformat()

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
# PROJECT INFORMATION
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
            max_tokens=1200
        )

        return jsonify({

            "project": PROJECT,

            "agent": agent,

            "model": MODEL,

            "reply": answer,

            "status": "success"

        })

    except Exception:

        app.logger.exception("Single agent request failed")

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

        app.logger.exception("Orchestrator failed")

        return jsonify({

            "error": "Team AI service is temporarily unavailable",

            "status": "error"

        }), 500


# ==========================================
# START SERVER
# ==========================================

if __name__ == "__main__":

    app.run(

        host="0.0.0.0",

        port=int(os.environ.get("PORT", 10000))

)
