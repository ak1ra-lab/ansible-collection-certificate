# Contributing

## Setup

Prerequisites: `uv`, a Podman daemon (rootless is enough locally; CI uses rootful),
and `go` on the controller for the `acme_dns` role's `go_build` dependency.

```shell
just sync
just collections-install-local
```

`just collections-install-local` installs the working tree, its Galaxy
dependencies, and the shared test-only collections into `.ansible/collections`
so lint, mypy, and docs resolve them. It also overlays the sibling
`ak1ra_lab.general` checkout when it exists; use `GENERAL_COLLECTION` to point
at another path:

```shell
GENERAL_COLLECTION=/path/to/ansible-collection-general just collections-install-local
```

`just collections-install` installs the released collection from Galaxy for a
consumer-style check. The local overlay is used by `ansible-lint`, mypy, docs,
and Molecule; tox-ansible and CI resolve the published general from Galaxy.

The repository's `ansible.cfg` pins `roles_path=./roles` and
`collections_path=./.ansible/collections`; it does not read user-level or
parent paths.

## Checks

```shell
just fmt
just typecheck
just secret-scan
uv run ansible-lint
uv run tox list --ansible
uv run tox -e sanity-py3.13-2.21 --ansible
uv run tox -e unit-py3.13-2.21 --ansible
uv run antsibull-changelog lint
ansible-galaxy collection build --output-path /tmp/collection-build
uv run python -m galaxy_importer.main \
  --git-clone-path . --output-path /tmp/collection-import --print-result
```

`ansible-test sanity` is the authoritative Python/Ansible gate and runs
through tox-ansible. `[tool.tox]`/`[tool.tox-ansible]` in `pyproject.toml`
define the ansible-core 2.19/2.20/2.21 plus weekly devel/milestone matrix;
there is no hand-maintained skip list. `ansible-test` selects
`tests/sanity/ignore-<major>.<minor>.txt` by the ansible-core version under
test, so when the devel/milestone job moves to a new minor, copy the current
ignore file to the new version. The tox environments install the
`galaxy.yml` dependencies, including `ak1ra_lab.general`, from Galaxy. To test
against an unpublished general change, use the local overlay for lint, mypy,
docs, and Molecule; tox-ansible and CI require the published general.

Python changes must pass ruff, ruff format and mypy. Ansible changes must pass
ansible-lint, `ansible-test sanity` and the relevant Molecule scenarios.

## Testing with Molecule

Molecule scenarios live flat under `extensions/molecule/<name>/`. Each
container-backed scenario owns its containers: the shared
`create.yml`/`destroy.yml` playbooks build names from the scenario name and a
checkout hash, so scenarios and parallel checkouts cannot collide. There is no
shared `default` lifecycle scenario and no `shared_state`.
`acme_dns_register_basic` and `cert_manager_render` run entirely on the
controller and create no containers.

| Scenario | Coverage |
| --- | --- |
| `acme_dns` | controller `go_build`, custom config directory with `-c`, config/unit rendering, systemd startup and `/register` API |
| `acme_dns_register_basic` | per-validation-domain acme-dns registration, mapping persistence and idempotence against a fake `/register` API |
| `certbot_apt` | apt install, Pebble ACME issuance via HTTP-01 with EAB, renewal configuration, role-managed unit, per-lineage deploy hook dispatch and timer |
| `certbot_pypi` | PyPI install into the managed venv, Cloudflare plugin, credentials, hook, cli.ini, logrotate and systemd units |
| `certbot_acmedns` | per-validation-domain acme-dns auth hook selection against a fake `/update` API |
| `cert_manager_render` | ClusterIssuer/Secret rendering, per-issuer Cloudflare and HTTP-01 solvers, EAB, shared/reference-only Secrets, manifest permissions (no cluster required) |
| `certspotter` | Debian package install, custom configuration directory, systemd service, native email recipients, hook configuration and teardown |

The managed nodes are the Debian 12/13 systemd images from
[ak1ra-lab/docker-systemd](https://github.com/ak1ra-lab/docker-systemd).

```shell
just sync
just collections-install-local    # lint/mypy/docs; Molecule uses its own copy
just molecule-test                # every scenario
just molecule-test-one certbot_pypi
just molecule-syntax
just molecule-list
```

Molecule's dependency action installs the test-only
`tests/requirements.yml`; ansible-compat's prerun installs the collection under
test and its `galaxy.yml` dependencies. The `just molecule-*` recipes run
`just collections-install-local` first, so they use the sibling general
checkout when it exists and keep Ansible data under the repository's
`.ansible/` directory. CI resolves general from Galaxy.

Podman is required. Rootless Podman works for the certificate scenarios; CI
uses rootful Podman for a uniform systemd container runtime. A Docker daemon
is supported as an alternative; set `MOLECULE_CONTAINER_RUNTIME=docker` for
every molecule invocation. The controller additionally needs `go` (the
`acme_dns` role builds its binary through `ak1ra_lab.general.go_build`) and
`uv` (the `certbot_pypi` scenario composes `pyproject_install`).

Molecule caches scenario state, so a changed `molecule.yml` needs
`molecule reset` (or `destroy`).

## Changelog

`CHANGELOG.rst` is generated by `antsibull-changelog`. Add a fragment under
`changelogs/fragments/` (for example `fix-certbot-renewal.yml`) instead of
editing the generated file. The first release starts at `0.1.0`.

## Documentation

The role argument specs in `roles/<role>/meta/argument_specs.yml` are the
canonical variable reference; the Sphinx site renders them as the generated
role reference. Role READMEs keep purpose, deployed artifacts, and examples,
not a duplicate of the variable tables. The collection must be installed in
`.ansible/collections` first (the just recipes do that).

```shell
just changelog-lint # antsibull-changelog fragment lint
just docs-lint    # antsibull-docs lint-collection-docs
just docs-build   # regenerate reference pages + sphinx-build -W
just docs-serve   # http://127.0.0.1:8000
```

## Releases

Check that the `ak1ra_lab.general` version required by `galaxy.yml` is
available on Galaxy before releasing this collection.

Per release:

1. Update `version` in `galaxy.yml` and `pyproject.toml`, run `uv lock`, and
   run `just changelog-release X.Y.Z` plus `just changelog-generate`.
2. Run `just all`, the supported `ansible-test sanity` and unit environments,
   and the release-scope Molecule scenarios. Use `just molecule-test` when
   changes span all roles.
3. Build and inspect the artifact with `just build`; verify `meta/runtime.yml`
   is in the tarball and run `galaxy-importer`.
4. Commit the release and tag it `vX.Y.Z`. The tag must match `galaxy.yml`.
5. Publish a GitHub release from that tag. The `Release` workflow runs in the
   protected `release` environment, builds the collection, verifies the tag,
   runs `galaxy-importer`, and publishes with `ANSIBLE_GALAXY_API_KEY`.
   Do not publish from a local shell or a non-tag commit.

The Galaxy API key is stored only as an environment secret on the protected
`release` environment. The workflow does not push tags or create releases.
