# Copyright: (c) 2026, ak1ra <ak1ra.komj@gmail.com>
# GNU General Public License v3.0+ (see LICENSE or https://www.gnu.org/licenses/gpl-3.0.txt)

"""Unit tests for the optional Cert Spotter Apprise hook."""

from __future__ import annotations

import importlib.util
import json
import subprocess
from pathlib import Path
from types import ModuleType
from unittest.mock import Mock

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "roles" / "certspotter" / "files" / "hook-apprise.py"
OPTIONS = ["--apprise", "/opt/apprise/bin/apprise", "--config", "/etc/certspotter/apprise.yml"]


@pytest.fixture
def hook(monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    monkeypatch.delenv("CERTSPOTTER_NOTIFY_EVENTS", raising=False)
    spec = importlib.util.spec_from_file_location("certspotter_apprise", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_discovered_certificate_builds_markdown_notification(
    hook: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cert_json = tmp_path / "cert.json"
    cert_json.write_text(
        json.dumps(
            {
                "dns_names": ["example.com", "sub.example.com"],
                "ip_addresses": ["192.0.2.10"],
                "issuer": {"friendly_name": "Test CA"},
                "not_before": "2026-11-01T00:00:00Z",
                "not_after": "2027-01-30T00:00:00Z",
            }
        ),
        encoding="utf-8",
    )
    fingerprint = "deadbeef" * 8
    monkeypatch.setenv("EVENT", "discovered_cert")
    monkeypatch.setenv("SUMMARY", "Certificate discovered for .example.com")
    monkeypatch.setenv("WATCH_ITEM", ".example.com")
    monkeypatch.setenv("CERT_SHA256", fingerprint)
    monkeypatch.setenv("LOG_URI", "https://ct-log.example.net/log/")
    monkeypatch.setenv("ENTRY_INDEX", "42")
    monkeypatch.setenv("JSON_FILENAME", str(cert_json))
    monkeypatch.setenv("CERTSPOTTER_NOTIFY_HOST_LABEL", "ct-monitor-01")
    run = Mock()
    monkeypatch.setattr(hook.subprocess, "run", run)

    assert hook.main([*OPTIONS, "--tag", "ops", "--tag", "sec", "--title-prefix", "[CT]", "--timeout", "25"]) == 0

    assert run.call_args.args[0] == [
        "/opt/apprise/bin/apprise",
        "--config=/etc/certspotter/apprise.yml",
        "--title=[CT] Certificate discovered for .example.com",
        "--input-format=markdown",
        "--notification-type=warning",
        "--storage-mode=memory",
        "--tag=ops",
        "--tag=sec",
    ]
    assert run.call_args.kwargs["timeout"] == 25
    body = run.call_args.kwargs["input"]
    assert "- **Host**: `ct-monitor-01`" in body
    assert "- **DNS Names**: `example.com`, `sub.example.com`" in body
    assert "- **IPs**: `192.0.2.10`" in body
    assert "- **Issuer**: Test CA" in body
    assert "- **CT Log**: `ct-log.example.net/log`" in body
    assert "- **Log Index**: `42`" in body
    assert f"https://ctlogs.dev/search?q={fingerprint}" in body


def test_error_event_builds_plain_text_notification(
    hook: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    error_file = tmp_path / "error.txt"
    error_file.write_text("ct log timeout", encoding="utf-8")
    monkeypatch.setenv("EVENT", "error")
    monkeypatch.setenv("ERROR_FILENAME", str(error_file))
    monkeypatch.setenv("CERTSPOTTER_NOTIFY_HOST_LABEL", "ct-monitor-02")
    run = Mock()
    monkeypatch.setattr(hook.subprocess, "run", run)

    assert hook.main([*OPTIONS, "--input-format", "text"]) == 0

    assert "--notification-type=failure" in run.call_args.args[0]
    assert "--input-format=text" in run.call_args.args[0]
    assert "Host: ct-monitor-02" in run.call_args.kwargs["input"]
    assert "ct log timeout" in run.call_args.kwargs["input"]


def test_event_filter_skips_delivery(hook: ModuleType, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("EVENT", "error")
    monkeypatch.setenv("CERTSPOTTER_NOTIFY_EVENTS", "discovered_cert")
    run = Mock()
    monkeypatch.setattr(hook.subprocess, "run", run)

    assert hook.main(OPTIONS) == 0
    run.assert_not_called()


@pytest.mark.parametrize("status", [1, 3, 4])
def test_apprise_unsuccessful_delivery_is_reported(
    hook: ModuleType, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], status: int
) -> None:
    run = Mock(side_effect=subprocess.CalledProcessError(status, ["apprise"]))
    monkeypatch.setattr(hook.subprocess, "run", run)

    assert hook.main(OPTIONS) == 1
    assert f"Apprise exited with status {status}" in capsys.readouterr().err
