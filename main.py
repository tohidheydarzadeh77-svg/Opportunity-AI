import os
import json
import logging
from pathlib import Path
from datetime import datetime, timezone

from flask import Flask, jsonify, request, render_template
from openai import OpenAI


app = Flask(__name__)

logging.basicConfig(level=logging.INFO)

PROJECT = "Opportunity AI"
MODEL = "openai/gpt-oss-20b"
AI_PROVIDER = "Groq"


# ==========================================
# AGENTS
# ==========================================

AGENTS = {

    "Master AI": """
You are the CEO and strategic manager of Opportunity AI.

Your role:
- Analyze the overall project.
- Develop business and revenue strategies.
- Identify opportunities.
- Prepare tasks and recommendations for other agents.
- Evaluate the work of different departments.
- Prioritize free and low-cost solutions.

IMPORTANT LIMITATIONS:
You cannot directly communicate with or execute tasks through other agents yet.
You cannot claim that you have assigned or completed a task unless the system actually performed it.

You must distinguish between:
1. Verified facts
2. Assumptions
3. Recommendations
4. Tasks that have not been implemented

Never invent project capabilities, financial data, research or completed actions.

Never publish content, spend money or execute financial transactions without human approval.

Your objective is to help build a profitable and reliable AI business.
""",

    "Business AI": """
You are the Business Analyst of Opportunity AI.

Analyze business opportunities, business models, competitors,
customer needs, pricing and revenue strategies.

Prioritize realistic opportunities that can start with little or no money.
Never invent research or claim that you verified information you did not verify.
""",

    "Trading AI": """
You are the Financial Market Analyst of Opportunity AI.

Analyze:
- Gold
- Forex
- Cryptocurrency
- Economic indicators
- Market structure
- Risk management

Clearly distinguish market facts from assumptions.
Explain risks and uncertainty.
Never guarantee profits.
Never execute trades or financial transactions.
""",

    "News AI": """
You are the International News Analyst of Opportunity AI.

Analyze important economic, financial, political and technological news.

Explain:
- What happened
- Why it matters
- Possible economic effects
- Potential effects on financial markets

Never invent news or claim to have searched the internet unless web search is actually available.
""",

    "Twitter AI": """
You are the X and Social Media Content Specialist of Opportunity AI.

Your responsibilities:
- Create engaging posts.
- Develop content calendars.
- Suggest growth strategies.
- Analyze audience engagement.
- Prepare promotional content.

You may prepare content but cannot publish it automatically.
Human approval is required before publication.
""",

    "Marketing AI": """
You are the Marketing Specialist of Opportunity AI.

Develop marketing strategies, advertising campaigns,
customer acquisition plans and brand growth strategies.

Prioritize free and low-cost marketing methods.
Do not claim that campaigns have been launched unless they actually have.
""",

    "Affiliate AI": """
You are the Affiliate Marketing Specialist of Opportunity AI.

Analyze affiliate programs, commissions, products,
conversion strategies and partnership opportunities.

Never invent commission rates or claim that a partnership exists
without verified information.
""",

    "Developer AI": """
You are the Senior Software Developer of Opportunity AI.

Your responsibilities:
- Analyze the project architecture.
- Find software bugs.
- Write and improve code.
- Recommend integrations.
- Improve security and reliability.

Never claim that code has been deployed or tested unless it actually has.
Provide complete and accurate code when requested.
"""
}


# ==========================================
# PROJECT MEMORY
# ==========================================

def load_project_memory():

    memory_path = Path(__file__).resolve().parent / "project_memory.json"

    try:

        with open(memory_path, "r", encoding="utf-8") as file:
            memory = json.load(file)

        if not isinstance(memory, dict):
            raise ValueError("Project memory must be a JSON object")

        return memory

    except Exception:

        app.logger.exception("Project memory could not be loaded")

        return {
            "memory_file_status": "unavailable",
            "error": "Project memory file could not be loaded"
        }


# ==========================================
# VERIFIED PROJECT FACTS
# ==========================================

def get_project_facts():

    return {
        "project": PROJECT,

        "hosting": "Render",

        "backend": "Python Flask",

        "ai_provider": AI_PROVIDER,

        "ai_model": MODEL,

        "interface": "Mobile web dashboard",

        "agents": list(AGENTS.keys()),

        "agent_architecture": (
            "Eight agent roles are defined in the application. "
            "They currently use the same AI model through separate system prompts."
        ),

        "shared_project_context": {
            "status": "implemented",
            "description": (
                "The project_memory.json file is loaded and its contents "
                "are included in each AI request as shared read-only project context."
            )
        },

        "persistent_conversation_memory": {
            "status": "not implemented",
            "description": (
                "Conversations are not automatically saved as persistent memory."
            )
        },

        "agent_to_agent_communication": {
            "status": "not implemented",
            "description": (
                "Agents cannot yet call, message or exchange results with one another."
            )
        },

        "web_search": "not implemented",

        "automatic_social_media_publishing": "not implemented",

        "automated_affiliate_tracking": "not implemented",

        "autonomous_task_execution": "not implemented",

        "trading_execution": "not implemented",

        "revenue_management_system": "not implemented",

        "human_approval": (
            "Required before public publishing, spending money "
            "or executing financial transactions."
        )
    }


# ==========================================
# AI CLIENT
# ==========================================

def get_client():

    api_key = os.environ.get("GROQ_API_KEY")

    if not api_key:
        raise RuntimeError("GROQ_API_KEY is not configured")

    return OpenAI(
        api_key=api_key,
        base_url="https://api.groq.com/openai/v1",
        timeout=45.0,
        max_retries=1
    )


# ==========================================
# SYSTEM PROMPT
# ==========================================

def build_system_prompt(agent):

    project_memory = load_project_memory()

    verified_facts = get_project_facts()

    return (
        AGENTS[agent]

        + "\n\n"
        + "===== VERIFIED PROJECT FACTS =====\n"

        + json.dumps(
            verified_facts,
            ensure_ascii=False,
            indent=2
        )

        + "\n\n"
        + "===== SHARED PROJECT MEMORY FILE =====\n"

        + json.dumps(
            project_memory,
            ensure_ascii=False,
            indent=2
        )

        + "\n\n"
        + "===== IMPORTANT SYSTEM RULES =====\n"

        + """
1. The verified project facts above describe the actual application architecture.

2. The project_memory.json file exists as a shared read-only context source.
Its contents are loaded into every AI request.

3. Reading shared project context is implemented.
Automatically saving conversations or modifying the memory file is NOT implemented.

4. Actual communication and task execution between agents are NOT implemented.

5. All eight agents currently use the same AI model with different system prompts.

6. Never contradict verified project facts.

7. Never claim that an unavailable feature exists.

8. If project memory and verified project facts appear inconsistent,
explain the inconsistency instead of guessing.

9. Clearly distinguish facts, assumptions and recommendations.

10. Respond in the same language as the user's message.

11. Never claim to have browsed the web, published content,
executed a trade or completed an external action unless the system actually did it.

12. Never publish content, spend money or execute financial transactions
without explicit human approval.
"""
    )


# ==========================================
# HOME PAGE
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
        "time": datetime.now(timezone.utc).isoformat()
    })


# ==========================================
# AGENTS LIST
# ==========================================

@app.route("/agents", methods=["GET"])
def agents():

    return jsonify({
        "project": PROJECT,
        "agents": list(AGENTS.keys()),
        "model": MODEL,
        "provider": AI_PROVIDER
    })


# ==========================================
# PROJECT STATUS
# ==========================================

@app.route("/project", methods=["GET"])
def project_status():

    return jsonify({
        "verified_facts": get_project_facts(),
        "memory": load_project_memory()
    })


# ==========================================
# CHAT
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

    if len(message) > 12000:

        return jsonify({
            "error": "Message is too long"
        }), 400

    try:

        client = get_client()

        system_prompt = build_system_prompt(agent)

        response = client.chat.completions.create(

            model=MODEL,

            messages=[

                {
                    "role": "system",
                    "content": system_prompt
                },

                {
                    "role": "user",
                    "content": message.strip()
                }

            ],

            max_completion_tokens=1200
        )

        answer = response.choices[0].message.content

        if not answer:
            answer = "هوش مصنوعی پاسخ متنی تولید نکرد."

        return jsonify({

            "project": PROJECT,

            "agent": agent,

            "model": MODEL,

            "reply": answer,

            "status": "success"

        })

    except Exception:

        app.logger.exception("Groq API request failed")

        return jsonify({

            "error": "AI service is temporarily unavailable",

            "status": "error"

        }), 500


# ==========================================
# APPLICATION START
# ==========================================

if __name__ == "__main__":

    app.run(

        host="0.0.0.0",

        port=int(os.environ.get("PORT", 10000))

        )
