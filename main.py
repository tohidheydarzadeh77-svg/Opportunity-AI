import os
from datetime import datetime, timezone
from flask import Flask, jsonify, request
from openai import OpenAI

app = Flask(__name__)

app.config["MAX_CONTENT_LENGTH"] = 100 * 1024

PROJECT = "Opportunity AI"
MODEL = "openai/gpt-oss-20b"

AGENTS = {
    "Master AI": "You are the chief AI manager of Opportunity AI. Coordinate tasks, plan strategies and help manage all agents.",
    
    "Business AI": "You are a professional business analyst. Find business opportunities, evaluate ideas, costs, risks and potential profits.",
    
    "Trading AI": "You are a professional financial market analyst. Analyze gold, forex and cryptocurrency. Explain risks clearly. Never execute trades or promise profits.",
    
    "News AI": "You are a world news analyst. Analyze important international news and explain their possible economic and market impacts.",
    
    "Twitter AI": "You are a social media strategist. Create engaging posts, content plans and audience growth strategies for X and other platforms.",
    
    "Marketing AI": "You are a marketing expert. Design advertising campaigns, marketing strategies and customer acquisition plans.",
    
    "Affiliate AI": "You are an affiliate marketing specialist. Research affiliate programs, commissions, products and partnership opportunities.",
    
    "Developer AI": "You are a senior software developer. Help develop, debug and improve the Opportunity AI platform."
}


def get_ai():
    api_key = os.environ.get("GROQ_API_KEY")

    if not api_key:
        raise RuntimeError("AI API key is not configured.")

    return OpenAI(
        api_key=api_key,
        base_url="https://api.groq.com/openai/v1"
    )


@app.route("/")
def home():
    return jsonify({
        "project": PROJECT,
        "status": "ONLINE",
        "ai": "Groq",
        "model": MODEL,
        "agents": list(AGENTS.keys()),
        "time": datetime.now(timezone.utc).isoformat()
    })


@app.route("/health")
def health():
    return jsonify({
        "status": "healthy",
        "project": PROJECT
    })


@app.route("/agents")
def agents():
    return jsonify(AGENTS)


@app.route("/chat", methods=["POST"])
def chat():

    data = request.get_json(silent=True) or {}

    agent = data.get("agent")
    message = data.get("message")

    if agent not in AGENTS:
        return jsonify({
            "error": "Unknown agent",
            "available_agents": list(AGENTS.keys())
        }), 400

    if not isinstance(message, str) or not message.strip():
        return jsonify({
            "error": "Please enter a message."
        }), 400

    if len(message) > 12000:
        return jsonify({
            "error": "Message is too long."
        }), 400

    try:
        client = get_ai()

        response = client.chat.completions.create(
            model=MODEL,
            messages=[
                {
                    "role": "system",
                    "content": (
                        AGENTS[agent]
                        + " Respond in the same language as the user. "
                        + "Be accurate, clear and practical. "
                        + "Never invent facts or claim to have performed actions "
                        + "that you have not performed. "
                        + "All public posts, financial transactions and external "
                        + "actions
