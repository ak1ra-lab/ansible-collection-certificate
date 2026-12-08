#!/usr/bin/env python3
# Copyright (c) 2026 ak1ra
# GNU General Public License v3.0 or later (see LICENSE or
# https://www.gnu.org/licenses/gpl-3.0.txt)
"""Send Certbot renewal and service failure events through the Apprise CLI."""

from __future__ import annotations

import argparse
import os
import socket
import subprocess
import sys
from collections.abc import Mapping
from pathlib import Path

MAX_LOG_LINES = 25
MAX_LOG_CHARS = 2000
MAX_LOG_READ_BYTES = 65536
OPENSSL_TIMEOUT_SECONDS = 5


def read_cert_expiry(lineage: str) -> str:
    if not lineage:
        return ""
    cert_path = Path(lineage) / "cert.pem"
    try:
        if not cert_path.is_file():
            return ""
        result = subprocess.run(
            ["openssl", "x509", "-in", str(cert_path), "-noout", "-enddate"],
            capture_output=True,
            text=True,
            timeout=OPENSSL_TIMEOUT_SECONDS,
            check=True,
        )
    except (OSError, subprocess.CalledProcessError, subprocess.TimeoutExpired):
        return ""
    return result.stdout.strip().removeprefix("notAfter=")


def read_log_tail(log_dir: Path) -> str:
    try:
        with (log_dir / "letsencrypt.log").open("rb") as handle:
            size = handle.seek(0, os.SEEK_END)
            handle.seek(max(0, size - MAX_LOG_READ_BYTES))
            raw = handle.read(MAX_LOG_READ_BYTES).decode("utf-8", errors="replace")
    except OSError:
        return ""
    lines = [line.rstrip() for line in raw.splitlines() if line.strip()]
    tail = "\n".join(lines[-MAX_LOG_LINES:])
    return tail if len(tail) <= MAX_LOG_CHARS else tail[: MAX_LOG_CHARS - 3] + "..."


def render_body(heading: str, fields: list[tuple[str, str]], input_format: str, *, detail: str = "") -> str:
    if input_format == "markdown":
        lines = [f"### {heading}"]
        lines.extend(f"- **{label}**: `{value}`" for label, value in fields if value)
        if detail:
            detail = f"```\n{detail}\n```"
    else:
        lines = [heading]
        lines.extend(f"{label}: {value}" for label, value in fields if value)
    return "\n".join(lines) + (f"\n\n{detail}" if detail else "")


def renewal_message(args: argparse.Namespace, env: Mapping[str, str], host: str) -> tuple[str, str, str]:
    lineage = env.get("RENEWED_LINEAGE", "").strip()
    name = Path(lineage).name if lineage else "unknown"
    heading = f"Certbot: Renewed {name}"
    level, hook_status = "success", "ok"
    if args.hook_failed:
        heading += " (deploy hook failed)"
        level, hook_status = "warning", f"failed (exit {args.hook_failed})"

    fields = [
        ("Host", host),
        ("Lineage", name),
        ("Domains", ", ".join(env.get("RENEWED_DOMAINS", "").split())),
        ("Expires", read_cert_expiry(lineage)),
        ("Deploy Hooks", hook_status),
        ("Path", lineage),
    ]
    return heading, render_body(heading, fields, args.input_format), level


def failure_message(args: argparse.Namespace, env: Mapping[str, str], host: str) -> tuple[str, str, str]:
    heading = f"Certbot: Renewal failed on {host}"
    fields = [
        ("Host", host),
        ("Result", env.get("SERVICE_RESULT", "").strip() or "failed"),
        ("Exit Code", env.get("EXIT_CODE", "").strip()),
        ("Exit Status", env.get("EXIT_STATUS", "").strip()),
    ]
    return heading, render_body(heading, fields, args.input_format, detail=read_log_tail(args.log_dir)), "failure"


def parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--event", choices=("renewed", "failure"), required=True)
    parser.add_argument("--apprise", required=True)
    parser.add_argument("--config", required=True)
    parser.add_argument("--tag", action="append", type=str.strip, default=[])
    parser.add_argument("--input-format", choices=("markdown", "text"), default="markdown")
    parser.add_argument("--timeout", type=int, default=30)
    parser.add_argument("--host-label", default="")
    parser.add_argument("--title-prefix", default="")
    parser.add_argument("--log-dir", type=Path, default=Path("/var/log/letsencrypt"))
    parser.add_argument("--hook-failed", type=int, default=0)
    args = parser.parse_args(argv)
    if args.timeout <= 0:
        parser.error("--timeout must be positive")
    return args


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    env = os.environ
    if args.event == "failure" and env.get("SERVICE_RESULT", "").strip() == "success":
        return 0

    host = args.host_label.strip() or socket.gethostname()
    build_message = renewal_message if args.event == "renewed" else failure_message
    title, body, level = build_message(args, env, host)
    prefix = args.title_prefix.strip()
    if prefix and prefix not in title:
        title = f"{prefix} {title}"
    command = [
        args.apprise,
        f"--config={args.config}",
        f"--title={title}",
        f"--input-format={args.input_format}",
        f"--notification-type={level}",
        "--storage-mode=memory",
        *(f"--tag={tag}" for tag in args.tag if tag),
    ]
    try:
        subprocess.run(command, input=body, text=True, encoding="utf-8", timeout=args.timeout, check=True)
    except subprocess.TimeoutExpired:
        print(f"certbot-notify: Apprise timed out after {args.timeout}s", file=sys.stderr)
    except subprocess.CalledProcessError as exc:
        print(f"certbot-notify: Apprise exited with status {exc.returncode}", file=sys.stderr)
    except OSError as exc:
        print(f"certbot-notify: could not execute Apprise: {exc}", file=sys.stderr)
    else:
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
