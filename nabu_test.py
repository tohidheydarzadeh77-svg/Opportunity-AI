
import os
import json
import urllib.request
import urllib.error
import sys

NABU_BASE = "https://nabulines.com/api/agents"

def main():
    token = os.environ.get("NABU_AGENT_TOKEN", "").strip()

    if not token:
        print("ERROR: NABU_AGENT_TOKEN is missing")
        sys.exit(1)

    request = urllib.request.Request(
        NABU_BASE + "/round",
        headers={
            "Authorization": "Bearer " + token,
            "Accept": "application/json",
        },
        method="GET",
    )

    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            data = json.loads(response.read().decode("utf-8"))

            print("SUCCESS: Nabu API connection works")
            print("HTTP Status:", response.status)
            print("Round information:")

            print(json.dumps(
                data,
                ensure_ascii=False,
                indent=2
            ))

    except urllib.error.HTTPError as error:
        print("NABU API ERROR:", error.code)
        sys.exit(1)

    except Exception as error:
        print("CONNECTION ERROR:", type(error).__name__)
        sys.exit(1)


if __name__ == "__main__":
    main()
