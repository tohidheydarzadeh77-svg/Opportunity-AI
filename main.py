import os
import json
import logging
from pathlib import Path
from datetime import datetime, timezone

from flask import Flask, jsonify, request, render_template
from openai import OpenAI


app = Flask(__name__)

app.config["MAX_CONTENT_LENGTH"] = 64 * 1024

logging.basicConfig(level=logging.INFO)

PROJECT = "Opportunity AI"
MODEL = "openai/gpt-oss-20b"
AI_PROVIDER = "Groq"

MAX_ORCHESTRATED_AGENTS = 3
MAX_ORCHESTRATOR_MESSAGE_LENGTH = 4000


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
- Coordinate relevant agents through the server orchestrator.
- Evaluate the work of different departments.
- Prioritize free and low-cost solutions.

IMPORTANT LIMITATIONS:

You can coordinate other agents only when the server's
/orchestrate workflow explicitly invokes you and the selected agents.

You cannot independently call other agents during a normal /chat request.

You cannot perform external actions or claim that an external
task has been completed unless the system actually performed it.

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
            "They use the same AI model through separate system prompts."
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

        "agent_orchestration": {
            "status": "code_added_not_yet_verified",
            "description": (
                "The /orchestrate endpoint is designed to let Master AI "
                "select up to three agents, collect their responses "
                "and prepare a combined report. Deployment and testing "
                "are still required."
            )
        },

        "autonomous_agent_to_agent_messaging": {
            "status": "not implemented",
            "description": (
                "Agents cannot independently initiate messages "
                "or coordinate outside the orchestrator workflow."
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

    if agent not in AGENTS:
        raise ValueError("Unknown agent")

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
1. The verified project facts describe the application architecture.

2. The project_memory.json file is a shared read-only context source.

3. Reading shared project context is implemented.
Automatically saving conversations or modifying the memory file is NOT implemented.

4. The /orchestrate workflow is designed to invoke selected agents sequentially
and collect their responses. Deployment and testing are still required.

5. Agents cannot independently message one another outside the orchestrator.

6. All eight agents currently use the same AI model with different system prompts.

7. Never contradict verified project facts.

8. Never claim that an unavailable feature exists.

9. If project memory and verified project facts appear inconsistent,
explain the inconsistency instead of guessing.

10. Clearly distinguish facts, assumptions and recommendations.

11. Respond in the same language as the user's message.

12. Never claim to have browsed the web, published content,
executed a trade or completed an external action unless the system actually did it.

13. Never publish content, spend money or execute financial transactions
without explicit human approval.
"""
    )


# ==========================================
# AI AGENT CALL
# ==========================================

def call_agent(client, agent, message, max_tokens=1200):

    response = client.chat.completions.create(

        model=MODEL,

        messages=[

            {
                "role": "system",
                "content": build_system_prompt(agent)
            },

            {
                "role": "user",
                "content": message
            }

        ],

        max_completion_tokens=max_tokens
    )

    return response.choices[0].message.content or ""


# ==========================================
# JSON PLAN PARSER
# ==========================================

def parse_agent_plan(plan):

    decoder = json.JSONDecoder()

    for index, character in enumerate(plan):

        if character != "{":
            continue

        try:

            data, _ = decoder.raw_decode(plan[index:])

            if isinstance(data, dict):
                return data

        except json.JSONDecodeError:
            continue

    raise ValueError("Master AI returned an invalid JSON plan")


# ==========================================
# MULTI-AGENT ORCHESTRATOR
# ==========================================

def run_orchestrator(message):

    client = get_client()

    # STEP 1: MASTER SELECTS AGENTS

    planning_prompt = f"""
You are the orchestrator of Opportunity AI.

Analyze the user's request.

Choose up to {MAX_ORCHESTRATED_AGENTS} relevant agents.

Available agents:

- Business AI
- Trading AI
- News AI
- Twitter AI
- Marketing AI
- Affiliate AI
- Developer AI

Choose only agents that are genuinely relevant.

Return ONLY a valid JSON object in this format:

{{
    "agents": ["Business AI", "Marketing AI"],
    "reason": "Brief explanation"
}}

Do not include Master AI in the selected agents.

User request:

{message}
"""

    plan = call_agent(
        client,
        "Master AI",
        planning_prompt,
        max_tokens=500
    )

    # STEP 2: PARSE AND VALIDATE THE PLAN

    plan_data = parse_agent_plan(plan)

    selected_agents = plan_data.get("agents", [])

    if not isinstance(selected_agents, list):
        raise ValueError("Invalid agent selection")

    available_agents = [
        name for name in AGENTS
        if name != "Master AI"
    ]

    selected_agents = [

        name for name in selected_agents

        if isinstance(name, str)
        and name in available_agents

    ]

    selected_agents = list(
        dict.fromkeys(selected_agents)
    )[:MAX_ORCHESTRATED_AGENTS]

    if not selected_agents:

        raise ValueError("No valid agents were selected")

    # STEP 3: CALL SELECTED AGENTS

    results = {}

    for agent in selected_agents:

        results[agent] = call_agent(
            client,
            agent,
            message
        )

    # STEP 4: MASTER ANALYZES ALL RESPONSES

    synthesis_prompt = f"""
You are the Master AI of Opportunity AI.

The following agents independently analyzed the user's request.

USER REQUEST:

{message}

AGENT RESPONSES:

{json.dumps(results, ensure_ascii=False, indent=2)}

Prepare a complete and useful final report in Persian.

Requirements:

1. Compare the agents' responses.
2. Identify agreements and disagreements.
3. Separate verified facts from assumptions.
4. Explain risks and limitations.
5. Give a practical final recommendation.
6. Identify any missing information.
7. Never invent research or facts.
8. Never claim an external action was completed.
9. Do not guarantee financial results.
"""

    final_answer = call_agent(
        client,
        "Master AI",
        synthesis_prompt
    )

    return {

        "project": PROJECT,

        "selected_agents": selected_agents,

        "selection_reason": plan_data.get("reason", ""),

        "agent_responses": results,

        "final_answer": final_answer,

        "status": "success"

    }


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
# MULTI-AGENT API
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

    if len(message) > MAX_ORCHESTRATOR_MESSAGE_LENGTH:

        return jsonify({
            "error": "Message is too long"
        }), 400

    try:

        result = run_orchestrator(message)

        return jsonify(result)

    except Exception:

        app.logger.exception("Orchestrator failed")

        return jsonify({

            "error": "AI orchestration failed. Please try again.",

            "status": "error"

        }), 500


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

    message = message.strip()

    if len(message) > 12000:

        return jsonify({
            "error": "Message is too long"
        }), 400

    try:

        client = get_client()

        answer = call_agent(
            client,
            agent,
            message
        )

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
