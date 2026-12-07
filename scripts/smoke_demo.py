"""Check a running API, its sample database and both live model calls."""

import argparse
import json
import time
from urllib import error, request


def get_json(url, payload=None, timeout=5):
    body = json.dumps(payload).encode() if payload is not None else None
    req = request.Request(url, data=body, headers={"Content-Type": "application/json"})
    with request.urlopen(req, timeout=timeout) as response:
        return json.load(response)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    args = parser.parse_args()
    base = args.base_url.rstrip("/")
    deadline = time.monotonic() + 120
    while True:
        try:
            if get_json(base + "/health").get("status") == "up":
                break
        except (OSError, ValueError):
            pass
        if time.monotonic() >= deadline:
            raise SystemExit("The API did not become ready within 120 seconds.")
        time.sleep(2)

    payload = {"database": "library", "policy": "always",
               "question": "How many rows are in the branches table? Return only the count."}
    try:
        answer = get_json(base + "/ask", payload, timeout=420)
    except error.HTTPError as exc:
        raise SystemExit(f"The API returned HTTP {exc.code}: {exc.read(1000).decode()}") from exc
    for stage in ("initial_execution", "execution"):
        if not answer[stage]["ok"] or answer[stage]["rows"] != [[3]]:
            raise SystemExit(f"Expected three branches at {stage}. Received {answer[stage]}")
    if answer["calls"] != 2 or not answer["reviewed"] or not answer["sql"].strip():
        raise SystemExit("Expected one SQL generation followed by one model review.")
    if answer["prompt_tokens"] <= 0 or answer["completion_tokens"] <= 0:
        raise SystemExit("The inference server must report input and output tokens.")
    print(json.dumps({k: answer[k] for k in ("model", "calls", "sql", "prompt_tokens",
                                            "completion_tokens", "execution")}, indent=2))


if __name__ == "__main__":
    main()
