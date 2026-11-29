#!/usr/bin/env python3
# Copyright (c) 2026 ak1ra
# GNU General Public License v3.0 or later (see LICENSE or
# https://www.gnu.org/licenses/gpl-3.0.txt)
"""Send SSLMate Cert Spotter notifications to one or more DingTalk webhooks.

Managed by ak1ra_lab.certificate.certspotter - do not edit.

Reads hook-scoped channel definitions from environment variables loaded by
systemd EnvironmentFile= (namespaced by --hook <ID>) and event metadata
exported by certspotter (certspotter-script). Supports optional per-channel
HMAC-SHA256 signing ("加签"), keyword mode ("自定义关键词"), and @-mentions.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import hmac
import json
import os
import socket
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

MAX_BODY_LENGTH = 8000
MAX_FILE_BYTES = 65536
MAX_DNS_NAMES = 20


def fail(message: str) -> None:
    print(f"certspotter-dingtalk: {message}", file=sys.stderr)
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


def sign_webhook_url(webhook_url: str, secret: str, timestamp_ms: int | None = None) -> str:
    if not secret:
        return webhook_url
    ts = str(timestamp_ms if timestamp_ms is not None else int(time.time() * 1000))
    string_to_sign = f"{ts}\n{secret}"
    digest = hmac.new(
        secret.encode("utf-8"),
        string_to_sign.encode("utf-8"),
        digestmod=hashlib.sha256,
    ).digest()
    signature = urllib.parse.quote_plus(base64.b64encode(digest).decode("ascii"))
    separator = "&" if "?" in webhook_url else "?"
    return f"{webhook_url}{separator}timestamp={ts}&sign={signature}"


def format_log_uri(log_uri: str) -> str:
    cleaned = log_uri.strip().rstrip("/")
    for scheme in ("https://", "http://"):
        if cleaned.lower().startswith(scheme):
            return cleaned[len(scheme) :]
    return cleaned


def build_markdown(keyword: str = "") -> tuple[str, str]:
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

    heading = (
        "Cert Spotter: Certificate Discovered"
        if event == "discovered_cert"
        else f"Cert Spotter: {event}"
    )
    title = summary or heading
    if keyword and keyword not in title:
        title = f"[{keyword}] {title}"
    title = truncate(title, 128)

    lines: list[str] = [f"### {heading}"]
    if keyword and keyword not in heading:
        lines.append(f"> {keyword}")
    if summary:
        lines.append(f"- **Summary**: {truncate(summary, 500)}")
    lines.append(f"- **Host**: `{host}`")
    lines.append(f"- **Event**: `{event}`")
    if watch_item:
        lines.append(f"- **Watch Item**: `{watch_item}`")

    dns_names = cert_data.get("dns_names")
    if isinstance(dns_names, list) and dns_names:
        shown = [str(name) for name in dns_names[:MAX_DNS_NAMES]]
        extra = len(dns_names) - len(shown)
        formatted = ", ".join(f"`{name}`" for name in shown)
        if extra > 0:
            formatted += f" (+{extra} more)"
        lines.append(f"- **DNS Names**: {formatted}")

    ip_addresses = cert_data.get("ip_addresses")
    if isinstance(ip_addresses, list) and ip_addresses:
        formatted_ips = ", ".join(f"`{ip}`" for ip in ip_addresses[:10])
        lines.append(f"- **IPs**: {formatted_ips}")

    issuer = issuer_dn or format_issuer(cert_data.get("issuer"))
    if issuer:
        lines.append(f"- **Issuer**: {truncate(issuer, 300)}")

    not_before = str(cert_data.get("not_before") or os.environ.get("NOT_BEFORE") or "").strip()
    not_after = str(cert_data.get("not_after") or os.environ.get("NOT_AFTER") or "").strip()
    if not_before or not_after:
        lines.append(f"- **Validity**: `{not_before or '?'}` -> `{not_after or '?'}`")

    if cert_sha256:
        lines.append(f"- **Cert SHA256**: `{cert_sha256}`")
    elif tbs_sha256:
        lines.append(f"- **TBS SHA256**: `{tbs_sha256}`")
    if pubkey_sha256:
        lines.append(f"- **Pubkey SHA256**: `{pubkey_sha256}`")
    if parse_error:
        lines.append(f"- **Parse Error**: {truncate(parse_error, 400)}")
    if log_uri:
        lines.append(f"- **CT Log**: `{format_log_uri(log_uri)}`")
    if entry_index:
        lines.append(f"- **Log Index**: `{entry_index}`")
    if cert_sha256:
        lines.append(
            f"- **Inspect**: [ctlogs.dev](https://ctlogs.dev/search?q={cert_sha256})"
            f" | [Censys](https://search.censys.io/certificates/{cert_sha256})"
        )

    detail_body = ""
    if event != "discovered_cert" or not cert_data:
        detail_body = read_text_file(
            os.environ.get("ERROR_FILENAME", "") or os.environ.get("TEXT_FILENAME", "")
        )

    text = "\n\n".join(lines)
    if detail_body:
        budget = MAX_BODY_LENGTH - len(text) - 32
        if budget > 64:
            text = f"{text}\n\n```\n{truncate(detail_body, budget)}\n```"

    return title, text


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


def send_channel(channel: dict[str, Any], timeout: float) -> str | None:
    webhook_url = str(channel.get("webhook_url") or "").strip()
    if not webhook_url:
        return "missing webhook_url"

    secret = str(channel.get("secret") or "").strip()
    keyword = str(channel.get("keyword") or "").strip()
    raw_mobiles = channel.get("at_mobiles")
    at_mobiles: list[str] = []
    if isinstance(raw_mobiles, list):
        at_mobiles = [str(item).strip() for item in raw_mobiles if str(item).strip()]
    is_at_all = parse_bool(channel.get("is_at_all"), False)

    title, text = build_markdown(keyword=keyword)
    if at_mobiles:
        mentions = " ".join(f"@{mobile}" for mobile in at_mobiles)
        text = f"{text}\n\n{mentions}"

    payload: dict[str, Any] = {
        "msgtype": "markdown",
        "markdown": {
            "title": title,
            "text": text,
        },
        "at": {
            "atMobiles": at_mobiles,
            "isAtAll": is_at_all,
        },
    }

    target_url = sign_webhook_url(webhook_url, secret)
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(
        target_url,
        data=data,
        method="POST",
        headers={"Content-Type": "application/json; charset=utf-8"},
    )

    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = response.read().decode("utf-8", errors="replace")
            if response.status != 200:
                return f"DingTalk webhook returned HTTP {response.status}: {body}"
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        return f"DingTalk webhook returned HTTP {exc.code}: {detail}"
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        reason = getattr(exc, "reason", exc)
        return f"cannot reach DingTalk webhook: {reason}"

    try:
        parsed = json.loads(body)
    except json.JSONDecodeError as exc:
        return f"DingTalk webhook returned invalid JSON: {exc}"

    if not isinstance(parsed, dict) or parsed.get("errcode") != 0:
        errcode = parsed.get("errcode") if isinstance(parsed, dict) else "unknown"
        errmsg = parsed.get("errmsg", body) if isinstance(parsed, dict) else body
        return f"DingTalk webhook rejected message (errcode={errcode}): {errmsg}"
    return None


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Cert Spotter DingTalk notification hook")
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

    channels = load_channels(prefix)
    timeout = env_timeout()

    errors: list[str] = []
    for idx, channel in enumerate(channels):
        err = send_channel(channel, timeout=timeout)
        if err is not None:
            errors.append(f"[{hook_id}#{idx}] {err}")

    if errors:
        fail("; ".join(errors))


if __name__ == "__main__":
    main()
