#!/usr/bin/env python3
"""Minimal machine client for DianDa's Agent capability.

Usage:
  python examples/agent-client.py --base https://your-service.example --question "几点关门？"

The question endpoint is public for demo use. Do not send personal data.
"""

from __future__ import annotations

import argparse
import json
import urllib.request


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", required=True)
    parser.add_argument("--store-id", default="store-demo")
    parser.add_argument("--question", required=True)
    args = parser.parse_args()

    base = args.base.rstrip("/")
    with urllib.request.urlopen(f"{base}/api/agent/capabilities", timeout=10) as response:
        capabilities = json.loads(response.read())
    payload = json.dumps({
        "store_id": args.store_id,
        "question": args.question,
        "session_id": "00000000-0000-4000-8000-000000000001",
    }, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(
        f"{base}/api/agent/ask",
        data=payload,
        method="POST",
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=15) as response:
        answer = json.loads(response.read())
    print(json.dumps({
        "capabilities": capabilities,
        "answer": answer,
        "disclaimer": "演示门店问答；不得发送个人信息。回答仅依据门店已发布知识。",
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
