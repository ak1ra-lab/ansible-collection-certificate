# Copyright: (c) 2026, ak1ra <ak1ra.komj@gmail.com>
# GNU General Public License v3.0+ (see LICENSE or https://www.gnu.org/licenses/gpl-3.0.txt)

"""Unit tests for the certspotter notification hook scripts."""

from __future__ import annotations

import base64
import hashlib
import hmac
import importlib.util
import json
import urllib.parse
from pathlib import Path
from types import ModuleType
from typing import Any, Self

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
FILES_DIR = REPO_ROOT / "roles" / "certspotter" / "files"


def load_hook_module(filename: str) -> ModuleType:
    path = FILES_DIR / filename
    spec = importlib.util.spec_from_file_location(path.stem.replace("-", "_"), path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class _FakeHTTPResponse:
    def __init__(self, payload: dict[str, Any], status: int = 200) -> None:
        self.status = status
        self._body = json.dumps(payload).encode("utf-8")

    def read(self) -> bytes:
        return self._body

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *args: object) -> None:
        return None


def test_telegram_hook_fans_out_across_multiple_channels(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    hook = load_hook_module("hook-telegram.py")
    cert_json = tmp_path / "cert.json"
    cert_json.write_text(
        json.dumps(
            {
                "dns_names": ["example.com", "a<b.example.com"],
                "issuer": {"friendly_name": "Let's Encrypt R10"},
                "not_before": "2026-11-01T00:00:00Z",
                "not_after": "2027-01-30T00:00:00Z",
            }
        ),
        encoding="utf-8",
    )

    monkeypatch.setenv("EVENT", "discovered_cert")
    monkeypatch.setenv("SUMMARY", "Certificate discovered for .example.com")
    monkeypatch.setenv("WATCH_ITEM", ".example.com")
    monkeypatch.setenv("CERT_SHA256", "deadbeef" * 8)
    monkeypatch.setenv("ISSUER_DN", "CN=R10, O=Let's Encrypt, C=US")
    monkeypatch.setenv("LOG_URI", "https://luoshu2027.trustasia.com/luoshu2027/")
    monkeypatch.setenv("ENTRY_INDEX", "865020413")
    monkeypatch.setenv("JSON_FILENAME", str(cert_json))
    monkeypatch.setenv("CERTSPOTTER_NOTIFY_HOST_LABEL", "ct-monitor-01")
    monkeypatch.setenv("CERTSPOTTER_HOOK_TG_OPS_BOT_TOKEN", "12345:secret-token")
    monkeypatch.setenv("CERTSPOTTER_HOOK_TG_OPS_API_BASE_URL", "https://tg.example.invalid/")
    monkeypatch.setenv("CERTSPOTTER_HOOK_TG_OPS_DISABLE_NOTIFICATION", "false")
    monkeypatch.setenv("CERTSPOTTER_HOOK_TG_OPS_DISABLE_WEB_PAGE_PREVIEW", "true")
    monkeypatch.setenv(
        "CERTSPOTTER_HOOK_TG_OPS_CHANNELS",
        json.dumps(
            [
                {"chat_id": "-100123456", "thread_id": "42"},
                {"chat_id": "-100999888", "disable_notification": True, "disable_web_page_preview": False},
            ]
        ),
    )

    captured: list[dict[str, Any]] = []

    def fake_urlopen(request: Any, timeout: float) -> _FakeHTTPResponse:
        captured.append(
            {
                "url": request.full_url,
                "timeout": timeout,
                "payload": json.loads(request.data.decode("utf-8")),
            }
        )
        return _FakeHTTPResponse({"ok": True, "result": {"message_id": len(captured)}})

    monkeypatch.setattr(hook.urllib.request, "urlopen", fake_urlopen)
    hook.main(["--hook", "TG_OPS"])

    assert len(captured) == 2
    assert captured[0]["url"] == "https://tg.example.invalid/bot12345:secret-token/sendMessage"
    assert captured[0]["payload"]["chat_id"] == "-100123456"
    assert captured[0]["payload"]["message_thread_id"] == 42
    assert captured[0]["payload"]["disable_notification"] is False
    assert captured[0]["payload"]["disable_web_page_preview"] is True
    assert captured[0]["payload"]["parse_mode"] == "HTML"
    text = captured[0]["payload"]["text"]
    assert "ct-monitor-01" in text
    assert "a&lt;b.example.com" in text
    assert "CN=R10, O=Let&#x27;s Encrypt, C=US" in text
    assert "<b>CT Log:</b> <code>luoshu2027.trustasia.com/luoshu2027</code>" in text
    assert "<b>Log Index:</b> <code>865020413</code>" in text
    assert "https://ctlogs.dev/search?q=" + ("deadbeef" * 8) in text
    assert "https://search.censys.io/certificates/" + ("deadbeef" * 8) in text

    assert captured[1]["payload"]["chat_id"] == "-100999888"
    assert "message_thread_id" not in captured[1]["payload"]
    assert captured[1]["payload"]["disable_notification"] is True
    assert captured[1]["payload"]["disable_web_page_preview"] is False


def test_telegram_hook_per_hook_event_filter_overrides_global(monkeypatch: pytest.MonkeyPatch) -> None:
    hook = load_hook_module("hook-telegram.py")
    monkeypatch.setenv("EVENT", "error")
    monkeypatch.setenv("CERTSPOTTER_NOTIFY_EVENTS", "discovered_cert,error")
    monkeypatch.setenv("CERTSPOTTER_HOOK_TG_AUDIT_EVENTS", "discovered_cert")
    monkeypatch.delenv("CERTSPOTTER_HOOK_TG_AUDIT_BOT_TOKEN", raising=False)

    # Filtered events exit cleanly without requiring credentials or network calls.
    hook.main(["--hook", "TG_AUDIT"])


def test_telegram_hook_delivers_remaining_channels_on_partial_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    hook = load_hook_module("hook-telegram.py")
    monkeypatch.setenv("EVENT", "discovered_cert")
    monkeypatch.setenv("CERTSPOTTER_HOOK_TG_MULTI_BOT_TOKEN", "12345:secret-token")
    monkeypatch.setenv(
        "CERTSPOTTER_HOOK_TG_MULTI_CHANNELS",
        json.dumps([{"chat_id": "-100111"}, {"chat_id": "-100222"}]),
    )

    attempted: list[str] = []

    def fake_urlopen(request: Any, timeout: float) -> _FakeHTTPResponse:
        payload = json.loads(request.data.decode("utf-8"))
        attempted.append(payload["chat_id"])
        if payload["chat_id"] == "-100111":
            return _FakeHTTPResponse({"ok": False, "description": "chat not found"})
        return _FakeHTTPResponse({"ok": True})

    monkeypatch.setattr(hook.urllib.request, "urlopen", fake_urlopen)
    with pytest.raises(SystemExit) as excinfo:
        hook.main(["--hook", "TG_MULTI"])
    assert excinfo.value.code == 1
    assert attempted == ["-100111", "-100222"]


def test_dingtalk_fans_out_across_signed_and_keyword_channels(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    hook = load_hook_module("hook-dingtalk.py")
    secret = "SECtestsecret123"
    timestamp_ms = 1700000000000
    signed = hook.sign_webhook_url(
        "https://oapi.dingtalk.com/robot/send?access_token=tok",
        secret,
        timestamp_ms=timestamp_ms,
    )
    expected_digest = hmac.new(
        secret.encode("utf-8"),
        f"{timestamp_ms}\n{secret}".encode(),
        digestmod=hashlib.sha256,
    ).digest()
    expected_sign = urllib.parse.quote_plus(base64.b64encode(expected_digest).decode("ascii"))
    assert signed == (
        f"https://oapi.dingtalk.com/robot/send?access_token=tok&timestamp={timestamp_ms}&sign={expected_sign}"
    )

    err_file = tmp_path / "error.txt"
    err_file.write_text("ct log timeout", encoding="utf-8")

    monkeypatch.setenv("EVENT", "error")
    monkeypatch.setenv("SUMMARY", "CT log fetch failed")
    monkeypatch.setenv("ERROR_FILENAME", str(err_file))
    monkeypatch.setenv(
        "CERTSPOTTER_HOOK_DT_SEC_CHANNELS",
        json.dumps(
            [
                {
                    "webhook_url": "https://ding.example.invalid/send?access_token=tok1",
                    "secret": secret,
                    "at_mobiles": ["13800138000"],
                    "is_at_all": False,
                },
                {
                    "webhook_url": "https://ding.example.invalid/send?access_token=tok2",
                    "keyword": "CT-ALERT",
                    "is_at_all": True,
                },
            ]
        ),
    )

    captured: list[dict[str, Any]] = []

    def fake_urlopen(request: Any, timeout: float) -> _FakeHTTPResponse:
        captured.append(
            {
                "url": request.full_url,
                "payload": json.loads(request.data.decode("utf-8")),
            }
        )
        return _FakeHTTPResponse({"errcode": 0, "errmsg": "ok"})

    monkeypatch.setattr(hook.urllib.request, "urlopen", fake_urlopen)
    hook.main(["--hook", "DT_SEC"])

    assert len(captured) == 2
    assert "&timestamp=" in captured[0]["url"]
    assert "&sign=" in captured[0]["url"]
    assert captured[0]["payload"]["msgtype"] == "markdown"
    assert "ct log timeout" in captured[0]["payload"]["markdown"]["text"]
    assert "@13800138000" in captured[0]["payload"]["markdown"]["text"]
    assert captured[0]["payload"]["at"] == {"atMobiles": ["13800138000"], "isAtAll": False}

    assert captured[1]["url"] == "https://ding.example.invalid/send?access_token=tok2"
    assert "[CT-ALERT]" in captured[1]["payload"]["markdown"]["title"]
    assert captured[1]["payload"]["at"] == {"atMobiles": [], "isAtAll": True}


def test_dingtalk_hook_delivers_remaining_channels_on_partial_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    hook = load_hook_module("hook-dingtalk.py")
    monkeypatch.setenv("EVENT", "discovered_cert")
    monkeypatch.setenv(
        "CERTSPOTTER_HOOK_DT_FAIL_CHANNELS",
        json.dumps(
            [
                {"webhook_url": "https://ding.example.invalid/send?access_token=bad"},
                {"webhook_url": "https://ding.example.invalid/send?access_token=good"},
            ]
        ),
    )

    urls: list[str] = []

    def fake_urlopen(request: Any, timeout: float) -> _FakeHTTPResponse:
        urls.append(request.full_url)
        if "access_token=bad" in request.full_url:
            return _FakeHTTPResponse({"errcode": 310000, "errmsg": "keywords not in content"})
        return _FakeHTTPResponse({"errcode": 0, "errmsg": "ok"})

    monkeypatch.setattr(hook.urllib.request, "urlopen", fake_urlopen)
    with pytest.raises(SystemExit) as excinfo:
        hook.main(["--hook", "DT_FAIL"])
    assert excinfo.value.code == 1
    assert len(urls) == 2
