#!/usr/bin/env python3
"""Redact private session material from evidence before publication.

JSON keys for credentials, cookies, client IPs and user agents are replaced.
JWTs and HTTP credential headers are scrubbed from embedded text. DNS answer
addresses are intentionally preserved: they are public probe evidence, not
client identifiers.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "evidence"
FILES = (".json", ".jsonl", ".txt")

KEY_TYPES = {
    "authorization": "token",
    "access_token": "token",
    "refresh_token": "token",
    "token": "token",
    "jwt": "token",
    "session_token": "token",
    "cookie": "cookie",
    "set_cookie": "cookie",
    "ip": "ip",
    "ip_address": "ip",
    "client_ip": "ip",
    "remote_ip": "ip",
    "remote_addr": "ip",
    "user_agent": "user-agent",
    "user-agent": "user-agent",
    "ua": "user-agent",
}
JWT_RE = re.compile(r"(?<![A-Za-z0-9_-])eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}")
AUTH_RE = re.compile(r"(?i)(\bAuthorization\s*:\s*(?:Bearer|Basic)\s+)\S+")
COOKIE_RE = re.compile(r"(?i)(\b(?:Cookie|Set-Cookie)\s*:\s*)[^\r\n]+")
UA_RE = re.compile(r"(?i)(\bUser-Agent\s*:\s*)[^\r\n]+")
CLIENT_IP_RE = re.compile(
    r"(?i)(\b(?:client[_ -]?ip|remote[_ -]?(?:ip|addr))\s*[:=]\s*)"
    r"(?:\d{1,3}\.){3}\d{1,3}"
)


def _key_type(key: object) -> str | None:
    normalized = str(key).strip().lower().replace("-", "_")
    return KEY_TYPES.get(normalized)


def redact_value(value: Any, key: object | None = None) -> Any:
    """Return a recursively sanitized copy without mutating caller data."""
    kind = _key_type(key) if key is not None else None
    if kind and value not in (None, "", [], {}):
        return f"[REDACTED:{kind}]"
    if isinstance(value, dict):
        return {k: redact_value(v, k) for k, v in value.items()}
    if isinstance(value, list):
        return [redact_value(v) for v in value]
    if isinstance(value, str):
        value = JWT_RE.sub("[REDACTED:token]", value)
        value = AUTH_RE.sub(r"\1[REDACTED:token]", value)
        value = COOKIE_RE.sub(r"\1[REDACTED:cookie]", value)
        value = UA_RE.sub(r"\1[REDACTED:user-agent]", value)
        value = CLIENT_IP_RE.sub(r"\1[REDACTED:ip]", value)
    return value


def transform_text(text: str) -> str:
    text = JWT_RE.sub("[REDACTED:token]", text)
    text = AUTH_RE.sub(r"\1[REDACTED:token]", text)
    text = COOKIE_RE.sub(r"\1[REDACTED:cookie]", text)
    text = UA_RE.sub(r"\1[REDACTED:user-agent]", text)
    return CLIENT_IP_RE.sub(r"\1[REDACTED:ip]", text)


def sanitize_file(path: Path) -> tuple[bool, str]:
    original = path.read_text(encoding="utf-8")
    if path.suffix == ".json":
        data = json.loads(original)
        cleaned = redact_value(data)
        if cleaned == data:
            return False, original
        return True, json.dumps(cleaned, ensure_ascii=False, indent=2) + "\n"
    if path.suffix == ".jsonl":
        lines = original.splitlines()
        cleaned_lines = []
        changed = False
        for line in lines:
            if not line.strip():
                cleaned_lines.append(line)
                continue
            value = json.loads(line)
            cleaned = redact_value(value)
            changed |= cleaned != value
            cleaned_lines.append(json.dumps(cleaned, ensure_ascii=False, separators=(",", ":")))
        return changed, "\n".join(cleaned_lines) + ("\n" if original.endswith("\n") else "")
    cleaned = transform_text(original)
    return cleaned != original, cleaned


def evidence_files(root: Path = EVIDENCE) -> list[Path]:
    return sorted(p for p in root.rglob("*") if p.is_file() and p.suffix in FILES)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Evidence redaction guard")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--write", action="store_true", help="rewrite files with redacted fields")
    mode.add_argument("--check", action="store_true", help="fail if redaction is needed (default)")
    parser.add_argument("--root", type=Path, default=EVIDENCE, help="evidence directory")
    args = parser.parse_args(argv)

    pending = []
    for path in evidence_files(args.root):
        try:
            changed, cleaned = sanitize_file(path)
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            print(f"ERROR {path.relative_to(args.root)}: {type(exc).__name__}: {exc}", file=sys.stderr)
            return 2
        if changed:
            pending.append((path, cleaned))
            print(f"REDACTION_REQUIRED {path.relative_to(args.root)}")

    if args.write:
        for path, cleaned in pending:
            path.write_text(cleaned, encoding="utf-8")
        print(f"REDACTED {len(pending)} file(s)")
        return 0
    if pending:
        print(f"FAIL: {len(pending)} evidence file(s) contain private session material", file=sys.stderr)
        return 1
    print("OK: evidence contains no unredacted session tokens, cookies, client IPs or user agents")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
