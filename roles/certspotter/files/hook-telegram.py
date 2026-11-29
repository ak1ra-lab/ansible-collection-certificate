#!/usr/bin/env python3
# Copyright (c) 2026 ak1ra
# GNU General Public License v3.0 or later (see LICENSE or
# https://www.gnu.org/licenses/gpl-3.0.txt)
"""Send SSLMate Cert Spotter notifications to one or more Telegram Bot chats.

Managed by ak1ra_lab.certificate.certspotter - do not edit.

Reads hook-scoped credentials and channel definitions from environment variables
loaded by systemd EnvironmentFile= (namespaced by --hook <ID>) and event
metadata exported by certspotter (certspotter-script).
"""

from __future__ import annotations

import argparse
import html
import json
import os
import socket
import sys
import urllib.error
import urllib.request
from typing import Any

MAX_MESSAGE_LENGTH = 4000
MAX_FILE_BYTES = 65536
MAX_DNS_NAMES = 20


def fail(message: str) -> None:
    print(f"certspotter-telegram: {message}", file=sys.stderr)
    sys.exit(1)


def parse_bool(value: Any, default: bool = False) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return default
    raw = str(value).strip().lower()
    if not raw:
        return default
    return raw in {"1", "true", "yes", "on"}


def env_timeout() -> float:
    raw = os.environ.get("CERTSPOTTER_NOTIFY_TIMEOUT", "15").strip()
    try:
        value = float(raw)
    except ValueError:
        return 15.0
    return value if value > 0 else 15.0


def should_notify(event: str, prefix: str) -> bool:
    raw = (
        os.environ.get(f"{prefix}EVENTS", "").strip()
        or os.environ.get("CERTSPOTTER_NOTIFY_EVENTS", "").strip()
    )
    if not raw:
        return True
    allowed = {item.strip() for item in raw.split(",") if item.strip()}
    return event in allowed


def read_text_file(path: str) -> str:
    if not path:
        return ""
    try:
        with open(path, encoding="utf-8", errors="replace") as handle:
            return handle.read(MAX_FILE_BYTES).strip()
    except OSError:
        return ""


def read_cert_json(path: str) -> dict[str, Any]:
    if not path:
        return {}
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def format_issuer(issuer: Any) -> str:
    if isinstance(issuer, str):
        return issuer.strip()
    if isinstance(issuer, dict):
        for key in ("friendly_name", "name", "common_name", "organization", "dn"):
            value = issuer.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
            if isinstance(value, list) and value:
                parts = [str(item).strip() for item in value if str(item).strip()]
                if parts:
                    return ", ".join(parts)
    return ""


def truncate(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    if limit <= 3:
        return text[:limit]
    return text[: limit - 3] + "..."


def format_log_uri(log_uri: str) -> str:
    cleaned = log_uri.strip().rstrip("/")
    for scheme in ("https://", "http://"):
        if cleaned.lower().startswith(scheme):
            return cleaned[len(scheme) :]
    return cleaned


def build_message() -> str:
    event = os.environ.get("EVENT", "unknown").strip() or "unknown"
    summary = os.environ.get("SUMMARY", "").strip()
    watch_item = os.environ.get("WATCH_ITEM", "").strip()
    cert_sha256 = os.environ.get("CERT_SHA256", "").strip()
    tbs_sha256 = os.environ.get("TBS_SHA256", "").strip()
    pubkey_sha256 = os.environ.get("PUBKEY_SHA256", "").strip()
    issuer_dn = os.environ.get("ISSUER_DN", "").strip()
    parse_error = os.environ.get("CERT_PARSE_ERROR", "").strip()
    log_uri = os.environ.get("LOG_URI", "").strip()
    entry_index = os.environ.get("ENTRY_INDEX", "").strip()
    host = (
        os.environ.get("CERTSPOTTER_NOTIFY_HOST_LABEL", "").strip()
        or socket.gethostname()
    )

    cert_data = read_cert_json(os.environ.get("JSON_FILENAME", ""))
    cert_sha256 = cert_sha256 or str(cert_data.get("cert_sha256") or "").strip()
    tbs_sha256 = tbs_sha256 or str(cert_data.get("tbs_sha256") or "").strip()
    pubkey_sha256 = pubkey_sha256 or str(cert_data.get("pubkey_sha256") or "").strip()

    title = (
        "Cert Spotter: Certificate Discovered"
        if event == "discovered_cert"
        else f"Cert Spotter: {event}"
    )

    lines: list[str] = [f"<b>{html.escape(title)}</b>"]
    if summary:
        lines.append(f"<b>Summary:</b> {html.escape(truncate(summary, 500))}")
    lines.append(f"<b>Host:</b> <code>{html.escape(host)}</code>")
    lines.append(f"<b>Event:</b> <code>{html.escape(event)}</code>")

    if watch_item:
        lines.append(f"<b>Watch Item:</b> <code>{html.escape(watch_item)}</code>")

    dns_names = cert_data.get("dns_names")
    if isinstance(dns_names, list) and dns_names:
        shown = [str(name) for name in dns_names[:MAX_DNS_NAMES]]
        extra = len(dns_names) - len(shown)
        formatted = ", ".join(f"<code>{html.escape(name)}</code>" for name in shown)
        if extra > 0:
            formatted += f" (+{extra} more)"
        lines.append(f"<b>DNS Names:</b> {formatted}")

    ip_addresses = cert_data.get("ip_addresses")
    if isinstance(ip_addresses, list) and ip_addresses:
        formatted_ips = ", ".join(
            f"<code>{html.escape(str(ip))}</code>" for ip in ip_addresses[:10]
        )
        lines.append(f"<b>IPs:</b> {formatted_ips}")

    issuer = issuer_dn or format_issuer(cert_data.get("issuer"))
    if issuer:
        lines.append(f"<b>Issuer:</b> {html.escape(truncate(issuer, 300))}")

    not_before = str(cert_data.get("not_before") or os.environ.get("NOT_BEFORE") or "").strip()
    not_after = str(cert_data.get("not_after") or os.environ.get("NOT_AFTER") or "").strip()
    if not_before or not_after:
        lines.append(
            f"<b>Validity:</b> <code>{html.escape(not_before or '?')}</code>"
            f" -&gt; <code>{html.escape(not_after or '?')}</code>"
        )

    if cert_sha256:
        lines.append(f"<b>Cert SHA256:</b> <code>{html.escape(cert_sha256)}</code>")
    elif tbs_sha256:
        lines.append(f"<b>TBS SHA256:</b> <code>{html.escape(tbs_sha256)}</code>")
    if pubkey_sha256:
        lines.append(f"<b>Pubkey SHA256:</b> <code>{html.escape(pubkey_sha256)}</code>")
    if parse_error:
        lines.append(f"<b>Parse Error:</b> {html.escape(truncate(parse_error, 400))}")
    if log_uri:
        lines.append(f"<b>CT Log:</b> <code>{html.escape(format_log_uri(log_uri))}</code>")
    if entry_index:
        lines.append(f"<b>Log Index:</b> <code>{html.escape(entry_index)}</code>")
    if cert_sha256:
        ctlogs_url = f"https://ctlogs.dev/search?q={cert_sha256}"
        censys_url = f"https://search.censys.io/certificates/{cert_sha256}"
        lines.append(
            f'<b>Inspect:</b> <a href="{html.escape(ctlogs_url, quote=True)}">ctlogs.dev</a>'
            f' | <a href="{html.escape(censys_url, quote=True)}">Censys</a>'
        )

    detail_body = ""
    if event != "discovered_cert" or not cert_data:
        detail_body = read_text_file(
            os.environ.get("ERROR_FILENAME", "") or os.environ.get("TEXT_FILENAME", "")
        )

    message = "\n".join(lines)
    if detail_body:
        budget = MAX_MESSAGE_LENGTH - len(message) - 32
        if budget > 64:
            snippet = truncate(detail_body, budget)
            message = f"{message}\n\n<pre>{html.escape(snippet)}</pre>"

    return message


def load_channels(prefix: str) -> list[dict[str, Any]]:
    raw = os.environ.get(f"{prefix}CHANNELS", "").strip()
    if not raw:
        fail(f"{prefix}CHANNELS must be set")
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError as exc:
        fail(f"{prefix}CHANNELS is not valid JSON: {exc}")
    if not isinstance(parsed, list) or not parsed:
        fail(f"{prefix}CHANNELS must be a non-empty JSON list")
    channels: list[dict[str, Any]] = []
    for idx, item in enumerate(parsed):
        if not isinstance(item, dict):
            fail(f"{prefix}CHANNELS[{idx}] must be a JSON object")
        channels.append(item)
    return channels


def send_channel(
    *,
    api_base: str,
    bot_token: str,
    message: str,
    channel: dict[str, Any],
    default_disable_notification: bool,
    default_disable_preview: bool,
    timeout: float,
) -> str | None:
    chat_id = str(channel.get("chat_id") or "").strip()
    if not chat_id:
        return "missing chat_id"

    payload: dict[str, Any] = {
        "chat_id": chat_id,
        "text": message,
        "parse_mode": "HTML",
        "disable_notification": parse_bool(
            channel.get("disable_notification"), default_disable_notification
        ),
        "disable_web_page_preview": parse_bool(
            channel.get("disable_web_page_preview"), default_disable_preview
        ),
    }

    thread_id = channel.get("thread_id")
    if thread_id is not None and str(thread_id).strip():
        try:
            payload["message_thread_id"] = int(str(thread_id).strip())
        except ValueError:
            return f"chat_id={chat_id}: invalid thread_id {thread_id!r}"

    data = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(
        f"{api_base}/bot{bot_token}/sendMessage",
        data=data,
        method="POST",
        headers={"Content-Type": "application/json; charset=utf-8"},
    )

    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = response.read().decode("utf-8", errors="replace")
            if response.status != 200:
                return f"chat_id={chat_id}: Telegram API returned HTTP {response.status}: {body}"
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        return f"chat_id={chat_id}: Telegram API returned HTTP {exc.code}: {detail}"
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        reason = getattr(exc, "reason", exc)
        return f"chat_id={chat_id}: cannot reach Telegram API at {api_base}: {reason}"

    try:
        parsed = json.loads(body)
    except json.JSONDecodeError as exc:
        return f"chat_id={chat_id}: Telegram API returned invalid JSON: {exc}"

    if not isinstance(parsed, dict) or not parsed.get("ok"):
        description = parsed.get("description", body) if isinstance(parsed, dict) else body
        return f"chat_id={chat_id}: Telegram API rejected message: {description}"
    return None


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Cert Spotter Telegram notification hook")
    parser.add_argument(
        "--hook",
        default=os.environ.get("CERTSPOTTER_HOOK_ID", "").strip(),
        help="Normalized hook identifier matching CERTSPOTTER_HOOK_<ID>_* variables",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> None:
    args = parse_args(argv)
    hook_id = args.hook.strip()
    if not hook_id:
        fail("hook identifier must be provided via --hook or CERTSPOTTER_HOOK_ID")
    prefix = f"CERTSPOTTER_HOOK_{hook_id}_"

    event = os.environ.get("EVENT", "unknown").strip() or "unknown"
    if not should_notify(event, prefix):
        return

    bot_token = os.environ.get(f"{prefix}BOT_TOKEN", "").strip()
    if not bot_token:
        fail(f"{prefix}BOT_TOKEN must be set")

    api_base = (
        os.environ.get(f"{prefix}API_BASE_URL", "https://api.telegram.org").strip().rstrip("/")
    )
    default_disable_notification = parse_bool(
        os.environ.get(f"{prefix}DISABLE_NOTIFICATION"), False
    )
    default_disable_preview = parse_bool(
        os.environ.get(f"{prefix}DISABLE_WEB_PAGE_PREVIEW"), True
    )
    channels = load_channels(prefix)
    message = build_message()
    timeout = env_timeout()

    errors: list[str] = []
    for idx, channel in enumerate(channels):
        err = send_channel(
            api_base=api_base,
            bot_token=bot_token,
            message=message,
            channel=channel,
            default_disable_notification=default_disable_notification,
            default_disable_preview=default_disable_preview,
            timeout=timeout,
        )
        if err is not None:
            errors.append(f"[{hook_id}#{idx}] {err}")

    if errors:
        fail("; ".join(errors))


if __name__ == "__main__":
    main()
