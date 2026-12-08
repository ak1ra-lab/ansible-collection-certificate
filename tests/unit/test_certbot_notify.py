# Copyright: (c) 2026, ak1ra <ak1ra.komj@gmail.com>
# GNU General Public License v3.0+ (see LICENSE or https://www.gnu.org/licenses/gpl-3.0.txt)

"""Unit tests for the Certbot notification hook."""

from __future__ import annotations

import importlib.util
import subprocess
from pathlib import Path
from types import ModuleType
from unittest.mock import Mock

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "roles" / "certbot" / "files" / "certbot-notify.py"
OPTIONS = ["--apprise", "/opt/apprise/bin/apprise", "--config", "/etc/letsencrypt/credentials/apprise.yml"]


@pytest.fixture
def notify() -> ModuleType:
    spec = importlib.util.spec_from_file_location("certbot_notify", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_renewal_passes_message_and_routing_to_apprise(
    notify: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    lineage = tmp_path / "live" / "example.com"
    lineage.mkdir(parents=True)
    (lineage / "cert.pem").touch()
    monkeypatch.setenv("RENEWED_LINEAGE", str(lineage))
    monkeypatch.setenv("RENEWED_DOMAINS", "example.com www.example.com")
    run = Mock(side_effect=[Mock(stdout="notAfter=Mar  1 00:00:00 2027 GMT\n"), None])
    monkeypatch.setattr(notify.subprocess, "run", run)

    assert (
        notify.main(
            [
                *OPTIONS,
                "--event",
                "renewed",
                "--tag",
                "ops",
                "--tag",
                "tls",
                "--timeout",
                "20",
                "--host-label",
                "edge-01",
                "--title-prefix",
                "[TLS]",
            ]
        )
        == 0
    )

    openssl, delivery = run.call_args_list
    assert openssl.args[0] == ["openssl", "x509", "-in", str(lineage / "cert.pem"), "-noout", "-enddate"]
    assert delivery.args[0] == [
        "/opt/apprise/bin/apprise",
        "--config=/etc/letsencrypt/credentials/apprise.yml",
        "--title=[TLS] Certbot: Renewed example.com",
        "--input-format=markdown",
        "--notification-type=success",
        "--storage-mode=memory",
        "--tag=ops",
        "--tag=tls",
    ]
    assert delivery.kwargs["timeout"] == 20
    body = delivery.kwargs["input"]
    assert "- **Host**: `edge-01`" in body
    assert "- **Lineage**: `example.com`" in body
    assert "- **Domains**: `example.com, www.example.com`" in body
    assert "- **Expires**: `Mar  1 00:00:00 2027 GMT`" in body
    assert "- **Deploy Hooks**: `ok`" in body


def test_deploy_hook_failure_is_a_renewal_warning(notify: ModuleType, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("RENEWED_LINEAGE", "/nonexistent/live/example.com")
    run = Mock()
    monkeypatch.setattr(notify.subprocess, "run", run)

    assert notify.main([*OPTIONS, "--event", "renewed", "--hook-failed", "1", "--input-format", "text"]) == 0

    assert "--notification-type=warning" in run.call_args.args[0]
    assert "--input-format=text" in run.call_args.args[0]
    assert "Deploy Hooks: failed (exit 1)" in run.call_args.kwargs["input"]


def test_successful_service_skips_failure_notification(notify: ModuleType, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SERVICE_RESULT", "success")
    run = Mock()
    monkeypatch.setattr(notify.subprocess, "run", run)

    assert notify.main([*OPTIONS, "--event", "failure"]) == 0
    run.assert_not_called()


def test_service_failure_includes_exit_status_and_log_tail(
    notify: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "letsencrypt.log").write_text("line 1\nRenewal failed: DNS error\n", encoding="utf-8")
    monkeypatch.setenv("SERVICE_RESULT", "exit-code")
    monkeypatch.setenv("EXIT_STATUS", "1")
    run = Mock()
    monkeypatch.setattr(notify.subprocess, "run", run)

    assert notify.main([*OPTIONS, "--event", "failure", "--host-label", "edge-02", "--log-dir", str(tmp_path)]) == 0

    assert "--notification-type=failure" in run.call_args.args[0]
    assert "--title=Certbot: Renewal failed on edge-02" in run.call_args.args[0]
    body = run.call_args.kwargs["input"]
    assert "- **Result**: `exit-code`" in body
    assert "- **Exit Status**: `1`" in body
    assert "Renewal failed: DNS error" in body


def test_apprise_timeout_returns_failure(
    notify: ModuleType, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("RENEWED_LINEAGE", raising=False)
    run = Mock(side_effect=subprocess.TimeoutExpired(["apprise"], 5))
    monkeypatch.setattr(notify.subprocess, "run", run)

    assert notify.main([*OPTIONS, "--event", "renewed", "--timeout", "5"]) == 1
    assert "timed out after 5s" in capsys.readouterr().err
