from flask import Flask, jsonify
from datetime import datetime

app = Flask(__name__)

PROJECT = "Opportunity AI"

AGENTS = {
    "Master AI": "System management",
    "Business AI": "Business opportunities",
    "Trading AI": "Financial analysis",
    "News AI": "World news",
    "Twitter AI": "Social media",
    "Marketing AI": "Marketing",
    "Affiliate AI": "Affiliate research",
    "Developer AI": "System development"
}

@app.route("/")
def home():
    return jsonify({
        "project": PROJECT,
        "status": "ONLINE",
        "agents": list(AGENTS.keys()),
        "time": datetime.utcnow().isoformat()
    })

@app.route("/agents")
def agents():
    return jsonify(AGENTS)

@app.route("/health")
def health():
    return jsonify({"status": "healthy"})

if __name__ == "__main__":
    import os
    app.run(
        host="0.0.0.0",
        port=int(os.environ.get("PORT", 10000))
    )
