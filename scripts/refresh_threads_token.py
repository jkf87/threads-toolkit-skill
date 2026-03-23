#!/usr/bin/env python3
"""Refresh a Meta Threads long-lived access token and update a local .env file."""

from __future__ import annotations

import argparse
import json
import sys
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path

API_BASE = "https://graph.threads.net/refresh_access_token"
TARGET_KEY = "THREADS_ACCESS_TOKEN"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Refresh a Threads long-lived token and rewrite THREADS_ACCESS_TOKEN in a .env file."
    )
    parser.add_argument("--env", required=True, help="Path to the .env file to update")
    parser.add_argument("--log-file", help="Optional log file path")
    parser.add_argument("--dry-run", action="store_true", help="Call the API but do not rewrite the .env file")
    parser.add_argument(
        "--timeout",
        type=int,
        default=30,
        help="HTTP timeout in seconds (default: 30)",
    )
    return parser.parse_args()


def load_env_lines(path: Path) -> list[str]:
    if not path.exists():
        raise FileNotFoundError(f"Env file not found: {path}")
    return path.read_text(encoding="utf-8").splitlines()


def extract_token(lines: list[str]) -> str:
    for line in lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, value = stripped.split("=", 1)
        if key == TARGET_KEY:
            return value.strip().strip('"').strip("'")
    raise ValueError(f"{TARGET_KEY} not found in env file")


def refresh_token(token: str, timeout: int) -> dict:
    query = urllib.parse.urlencode(
        {
            "grant_type": "th_refresh_token",
            "access_token": token,
        }
    )
    url = f"{API_BASE}?{query}"
    request = urllib.request.Request(url, method="GET")
    with urllib.request.urlopen(request, timeout=timeout) as response:
        payload = response.read().decode("utf-8")
    try:
        data = json.loads(payload)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"Invalid JSON from Threads API: {payload}") from exc
    return data


def replace_token(lines: list[str], new_token: str) -> list[str]:
    updated = []
    replaced = False
    for line in lines:
        if line.startswith(f"{TARGET_KEY}="):
            updated.append(f"{TARGET_KEY}={new_token}")
            replaced = True
        else:
            updated.append(line)
    if not replaced:
        updated.append(f"{TARGET_KEY}={new_token}")
    return updated


def append_log(path: Path | None, message: str) -> None:
    if not path:
        return
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(f"[{timestamp}] {message}\n")


def main() -> int:
    args = parse_args()
    env_path = Path(args.env).expanduser()
    log_path = Path(args.log_file).expanduser() if args.log_file else None

    try:
        lines = load_env_lines(env_path)
        current_token = extract_token(lines)
        data = refresh_token(current_token, args.timeout)
        new_token = data.get("access_token")

        if not isinstance(new_token, str) or not new_token.strip():
            error_message = data.get("error", data)
            append_log(log_path, f"Threads token refresh failed: {error_message}")
            print(json.dumps({"ok": False, "error": error_message}, ensure_ascii=False))
            return 1

        expires_in = data.get("expires_in")
        result = {
            "ok": True,
            "updated": not args.dry_run,
            "env": str(env_path),
            "expires_in": expires_in,
        }

        if args.dry_run:
            append_log(log_path, "Threads token refresh dry-run succeeded")
            print(json.dumps(result, ensure_ascii=False))
            return 0

        updated_lines = replace_token(lines, new_token)
        env_path.write_text("\n".join(updated_lines) + "\n", encoding="utf-8")
        append_log(log_path, "Threads token refresh succeeded")
        print(json.dumps(result, ensure_ascii=False))
        return 0

    except urllib.error.HTTPError as exc:  # type: ignore[attr-defined]
        body = exc.read().decode("utf-8", errors="replace")
        append_log(log_path, f"Threads token refresh HTTP error {exc.code}: {body}")
        print(json.dumps({"ok": False, "error": f"HTTP {exc.code}", "body": body}, ensure_ascii=False))
        return 1
    except Exception as exc:
        append_log(log_path, f"Threads token refresh error: {exc}")
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
        return 1


if __name__ == "__main__":
    sys.exit(main())
