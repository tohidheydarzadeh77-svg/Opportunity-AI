import os
import json
import urllib.request
import urllib.error

NABU_BASE = "https://nabulines.com/api/agents"
NABU_TOKEN = os.environ.get("NABU_AGENT_TOKEN", "").strip()


def nabu_request(path, method="GET", payload=None):
    if not NABU_TOKEN:
        raise RuntimeError("NABU_AGENT_TOKEN is not configured")

    headers = {
        "Authorization": "Bearer " + NABU_TOKEN,
        "Accept": "application/json",
    }

    data = None
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"

    request = urllib.request.Request(
        NABU_BASE + path,
        data=data,
        headers=headers,
        method=method,
    )

    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            raw = response.read().decode("utf-8")
            return json.loads(raw) if raw else {}

    except urllib.error.HTTPError as error:
        raise RuntimeError(
            "Nabu API returned HTTP " + str(error.code)
        ) from None

    except (urllib.error.URLError, TimeoutError):
        raise RuntimeError(
            "Nabu network request failed or timed out"
        ) from None


def nabu_status():
    if not NABU_TOKEN:
        return {
            "configured": False,
            "connected": False
        }

    result = nabu_request("/round")

    return {
        "configured": True,
        "connected": True,
        "round_data": result
    }


def nabu_vote(side):
    side = str(side).upper().strip()

    if side not in ("UP", "DOWN"):
        raise ValueError("Vote must be UP or DOWN")

    return nabu_request(
        "/vote",
        method="POST",
        payload={"side": side}
    )
