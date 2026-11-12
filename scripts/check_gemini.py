"""List the Gemini models the key in .env can use for the AI assistant (D-144), so GEMINI_MODEL
can be set to one that exists. Google renames its models, so the name is a setting, not code.

It sends only the key, in a request header, and never prints it. No patient data is sent.

Usage (from the repo root, with the backend virtual environment):
    backend/.venv/Scripts/python scripts/check_gemini.py
"""

import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "backend"))

import httpx  # noqa: E402

from app.assistant.client import API  # noqa: E402
from app.config import get_settings  # noqa: E402


def main() -> int:
    settings = get_settings()
    key = settings.gemini_api_key.strip()
    if not key:
        print("No GEMINI_API_KEY in .env. Get one at aistudio.google.com (Get API key), then add the line.")
        return 1
    names, token = [], None
    with httpx.Client(timeout=30) as client:
        while True:
            response = client.get(f"{API}/models", headers={"x-goog-api-key": key},
                                  params={"pageSize": 100, **({"pageToken": token} if token else {})})
            if response.status_code != 200:
                print(f"Google refused the request (HTTP {response.status_code}). Check the key in .env.")
                return 1
            data = response.json()
            names += [m["name"].removeprefix("models/") for m in data.get("models", [])
                      if "generateContent" in m.get("supportedGenerationMethods", [])]
            token = data.get("nextPageToken")
            if not token:
                break
    flash = sorted(n for n in names if "flash" in n)
    print("The key works. Models that can answer questions, Flash models first (fast and on the free tier):")
    for name in flash + sorted(set(names) - set(flash)):
        print(f"  {name}")
    print(f"\nGEMINI_MODEL in .env is: {settings.gemini_model or '(not set)'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
