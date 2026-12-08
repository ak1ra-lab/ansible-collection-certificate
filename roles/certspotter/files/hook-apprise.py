#!/usr/bin/env python3
# Copyright (c) 2026 ak1ra
# GNU General Public License v3.0 or later (see LICENSE or
# https://www.gnu.org/licenses/gpl-3.0.txt)
"""Send SSLMate Cert Spotter hook events through the Apprise CLI."""

from __future__ import annotations

import argparse
import json
import os
import socket
import subprocess
import sys
from collections.abc import Mapping
from pathlib import Path

MAX_BODY_LENGTH = 8000
MAX_FILE_BYTES = 65536
MAX_DNS_NAMES = 20
MAX_IP_ADDRESSES = 10


def read_text_file(path: str) -> str:
    if not path:
        return ""
    try:
        with Path(path).open("rb") as handle:
            return handle.read(MAX_FILE_BYTES).decode("utf-8", errors="replace").strip()
    except OSError:
        return ""


def read_cert_json(path: str) -> dict[str, object]:
    if not path:
        return {}
    try:
        with Path(path).open(encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def format_issuer(issuer: object) -> str:
    if isinstance(issuer, str):
        return issuer.strip()
    if isinstance(issuer, dict):
        for key in ("friendly_name", "name", "common_name", "organization", "dn"):
            value = issuer.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
            if isinstance(value, list):
                parts = [str(item).strip() for item in value]
                if any(parts):
                    return ", ".join(filter(None, parts))
    return ""


def truncate(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: limit - 3] + "..."


def format_list(values: object, limit: int, *, markdown: bool, show_remaining: bool = False) -> str:
    if not isinstance(values, list):
        return ""
    shown = ", ".join(f"`{value}`" if markdown else str(value) for value in values[:limit])
    if show_remaining and len(values) > limit:
        shown += f" (+{len(values) - limit} more)"
    return shown


def notification_level(event: str) -> str:
    event = event.lower()
    if event == "discovered_cert":
        return "warning"
    if "error" in event or "fail" in event:
        return "failure"
    return "info"


def build_message(event: str, env: Mapping[str, str], *, title_prefix: str, markdown: bool) -> tuple[str, str]:
    certificate = read_cert_json(env.get("JSON_FILENAME", ""))
    summary = env.get("SUMMARY", "").strip()
    heading = "Cert Spotter: Certificate Discovered" if event == "discovered_cert" else f"Cert Spotter: {event}"
    title = summary or heading
    if title_prefix and title_prefix not in title:
        title = f"{title_prefix} {title}"

    host = env.get("CERTSPOTTER_NOTIFY_HOST_LABEL", "").strip() or socket.gethostname()
    cert_hash = env.get("CERT_SHA256", "").strip() or str(certificate.get("cert_sha256") or "").strip()
    tbs_hash = env.get("TBS_SHA256", "").strip() or str(certificate.get("tbs_sha256") or "").strip()
    pubkey_hash = env.get("PUBKEY_SHA256", "").strip() or str(certificate.get("pubkey_sha256") or "").strip()
    issuer = env.get("ISSUER_DN", "").strip() or format_issuer(certificate.get("issuer"))
    not_before = str(certificate.get("not_before") or env.get("NOT_BEFORE") or "").strip()
    not_after = str(certificate.get("not_after") or env.get("NOT_AFTER") or "").strip()
    log_uri = env.get("LOG_URI", "").strip().rstrip("/")
    for scheme in ("https://", "http://"):
        if log_uri.lower().startswith(scheme):
            log_uri = log_uri[len(scheme) :]
            break

    def code(value: str) -> str:
        return f"`{value}`" if value and markdown else value

    validity = f"{code(not_before or '?')} -> {code(not_after or '?')}" if not_before or not_after else ""
    fields = [
        ("Summary", truncate(summary, 500)),
        ("Host", code(host)),
        ("Event", code(event)),
        ("Watch Item", code(env.get("WATCH_ITEM", "").strip())),
        ("DNS Names", format_list(certificate.get("dns_names"), MAX_DNS_NAMES, markdown=markdown, show_remaining=True)),
        ("IPs", format_list(certificate.get("ip_addresses"), MAX_IP_ADDRESSES, markdown=markdown)),
        ("Issuer", truncate(issuer, 300)),
        ("Validity", validity),
        ("Cert SHA256" if cert_hash else "TBS SHA256", code(cert_hash or tbs_hash)),
        ("Pubkey SHA256", code(pubkey_hash)),
        ("Parse Error", truncate(env.get("CERT_PARSE_ERROR", "").strip(), 400)),
        ("CT Log", code(log_uri)),
        ("Log Index", code(env.get("ENTRY_INDEX", "").strip())),
    ]
    if cert_hash:
        ctlogs = f"https://ctlogs.dev/search?q={cert_hash}"
        censys = f"https://search.censys.io/certificates/{cert_hash}"
        if markdown:
            fields.append(("Inspect", f"[ctlogs.dev]({ctlogs}) | [Censys]({censys})"))
        else:
            fields.extend([("Inspect", ctlogs), ("Censys", censys)])

    if markdown:
        lines = [f"### {heading}"]
        lines.extend(f"- **{label}**: {value}" for label, value in fields if value)
    else:
        lines = [heading]
        lines.extend(f"{label}: {value}" for label, value in fields if value)

    body = "\n".join(lines)
    if event != "discovered_cert" or not certificate:
        detail = read_text_file(env.get("ERROR_FILENAME") or env.get("TEXT_FILENAME", ""))
        budget = MAX_BODY_LENGTH - len(body) - (32 if markdown else 16)
        if detail and budget > 64:
            detail = truncate(detail, budget)
            body += f"\n\n```\n{detail}\n```" if markdown else f"\n\n{detail}"
    return truncate(title, 128), body


def parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apprise", required=True)
    parser.add_argument("--config", required=True)
    parser.add_argument("--tag", action="append", type=str.strip, default=[])
    parser.add_argument("--input-format", choices=("markdown", "text"), default="markdown")
    parser.add_argument("--timeout", type=int, default=30)
    parser.add_argument("--title-prefix", default="")
    args = parser.parse_args(argv)
    if args.timeout <= 0:
        parser.error("--timeout must be positive")
    return args


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    env = os.environ
    event = env.get("EVENT", "").strip() or "unknown"
    allowed = {value.strip() for value in env.get("CERTSPOTTER_NOTIFY_EVENTS", "").split(",")} - {""}
    if allowed and event not in allowed:
        return 0

    title, body = build_message(
        event, env, title_prefix=args.title_prefix.strip(), markdown=args.input_format == "markdown"
    )
    command = [
        args.apprise,
        f"--config={args.config}",
        f"--title={title}",
        f"--input-format={args.input_format}",
        f"--notification-type={notification_level(event)}",
        "--storage-mode=memory",
        *(f"--tag={tag}" for tag in args.tag if tag),
    ]
    try:
        subprocess.run(command, input=body, text=True, encoding="utf-8", timeout=args.timeout, check=True)
    except subprocess.TimeoutExpired:
        print(f"certspotter-apprise: Apprise timed out after {args.timeout}s", file=sys.stderr)
    except subprocess.CalledProcessError as exc:
        print(f"certspotter-apprise: Apprise exited with status {exc.returncode}", file=sys.stderr)
    except OSError as exc:
        print(f"certspotter-apprise: could not execute Apprise: {exc}", file=sys.stderr)
    else:
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
