import os
from datetime import datetime, timezone

from flask import Flask, jsonify, request, render_template
from openai import OpenAI

app = Flask(__name__)

PROJECT = "Opportunity AI"
MODEL = "openai/gpt-oss-20b"

AGENTS = {
    "Master AI": "You are the chief manager of Opportunity AI. Coordinate tasks and create strategies.",
    "Business AI": "You are a professional business analyst. Find and evaluate business opportunities.",
    "Trading AI": "You are a financial analyst. Analyze gold, forex and crypto. Explain risks. Never execute trades.",
    "News AI": "You are an international news analyst. Explain important news and their economic effects.",
    "Twitter AI": "You are an expert in X and social media. Create engaging posts and growth strategies.",
    "Marketing AI": "You are a marketing expert. Design advertising campaigns and customer acquisition strategies.",
    "Affiliate AI": "You are an affiliate marketing expert. Research products, commissions and partnerships.",
    "Developer AI": "You are a senior software developer. Build, debug and improve Opportunity AI."
}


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


@app.route("/", methods=["GET"])
def home():
    return render_template("index.html")
    return jsonify({
        "project": PROJECT,
        "status": "ONLINE",
        "ai_provider": "Groq",
        "model": MODEL,
        "agents": list(AGENTS.keys()),
        "time": datetime.now(timezone.utc).isoformat()
    })


@app.route("/health", methods=["GET"])
def health():
    return jsonify({
        "status": "healthy",
        "project": PROJECT
    })


@app.route("/agents", methods=["GET"])
def agents():
    return jsonify(AGENTS)


@app.route("/chat", methods=["POST"])
def chat():
    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return jsonify({"error": "Invalid JSON"}), 400

    agent = data.get("agent")
    message = data.get("message")

    if not isinstance(agent, str) or agent not in AGENTS:
        return jsonify({
            "error": "Unknown agent",
            "available_agents": list(AGENTS.keys())
        }), 400

    if not isinstance(message, str) or not message.strip():
        return jsonify({"error": "Message is required"}), 400

    if len(message) > 12000:
        return jsonify({"error": "Message is too long"}), 400

    try:
        client = get_client()

        response = client.chat.completions.create(
            model=MODEL,
            messages=[
                {
                    "role": "system",
                    "content": (
                        AGENTS[agent]
                        + " Respond in the same language as the user."
                        + " Be accurate, clear and practical."
                        + " Never invent facts or claim actions you did not perform."
                        + " Never execute financial transactions."
                        + " Never publish public content without human approval."
                    )
                },
                {
                    "role": "user",
                    "content": message.strip()
                }
            ],
            max_completion_tokens=1200
        )

        answer = response.choices[0].message.content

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


if __name__ == "__main__":
    app.run(
        host="0.0.0.0",
        port=int(os.environ.get("PORT", 10000))
    )
