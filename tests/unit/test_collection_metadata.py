# Copyright: (c) 2026, ak1ra <ak1ra.komj@gmail.com>
# GNU General Public License v3.0+ (see LICENSE or https://www.gnu.org/licenses/gpl-3.0.txt)

"""Packaging contract tests for the certificate collection.

The collection has no Python plugins yet, but the Galaxy metadata and the
runtime requirement are part of the public contract and are easy to break
during a release. These tests run in the standard tox-ansible unit env.
"""

from __future__ import annotations

import re
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]


def load_yaml(path: str) -> dict:
    return yaml.safe_load((REPO_ROOT / path).read_text(encoding="utf-8"))


def test_galaxy_metadata() -> None:
    galaxy = load_yaml("galaxy.yml")

    assert galaxy["namespace"] == "ak1ra_lab"
    assert galaxy["name"] == "certificate"
    # The release tag is checked against galaxy.yml by the release workflow;
    # do not duplicate the current release number here.
    assert re.fullmatch(r"\d+\.\d+\.\d+", galaxy["version"])
    assert galaxy["license"] == ["GPL-3.0-or-later"]
    assert galaxy["dependencies"] == {
        "ak1ra_lab.general": ">=0.4.0",
        "community.general": ">=8.0.0",
        "kubernetes.core": ">=6.0.0",
    }
    assert "build_ignore" in galaxy
    assert "manifest" not in galaxy


def test_runtime_requires_supported_ansible_core() -> None:
    runtime = load_yaml("meta/runtime.yml")

    assert runtime["requires_ansible"] == ">=2.19.0"


def test_every_role_requires_supported_ansible_core() -> None:
    roles = sorted(path.parent.parent.name for path in (REPO_ROOT / "roles").glob("*/meta/main.yml"))

    assert roles == ["acme_dns", "acme_dns_register", "cert_manager", "certbot", "certspotter"]
    for role in roles:
        meta = load_yaml(f"roles/{role}/meta/main.yml")
        assert meta["galaxy_info"]["min_ansible_version"] == "2.19"
        assert meta["galaxy_info"]["license"] == "GPL-3.0-or-later"
        assert meta["galaxy_info"]["platforms"] == [
            {"name": "Debian", "versions": ["trixie", "bookworm"]},
        ]


def test_role_argument_specs_match_defaults() -> None:
    roles = sorted(path.parent.parent.name for path in (REPO_ROOT / "roles").glob("*/meta/argument_specs.yml"))

    assert roles == ["acme_dns", "acme_dns_register", "cert_manager", "certbot", "certspotter"]
    for role in roles:
        spec_path = REPO_ROOT / f"roles/{role}/meta/argument_specs.yml"
        spec_text = spec_path.read_text(encoding="utf-8")
        assert spec_text.startswith("---\n"), f"{spec_path} must start with '---'"

        spec = yaml.safe_load(spec_text)
        options = spec["argument_specs"]["main"]["options"]
        defaults = load_yaml(f"roles/{role}/defaults/main.yml") or {}

        for name in defaults:
            assert name in options, f"{role}: default {name} missing from argument_specs.yml"
            if "default" in options[name]:
                assert options[name]["default"] == defaults[name], f"{role}: default mismatch for {name}"

        for name, option in options.items():
            if option.get("required"):
                assert name not in defaults, (
                    f"{role}: required option {name} must not have a default in defaults/main.yml"
                )
            else:
                assert name in defaults, f"{role}: optional spec {name} missing from defaults/main.yml"
