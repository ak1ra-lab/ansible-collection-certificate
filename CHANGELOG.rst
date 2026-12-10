===============================================
ak1ra\_lab.certificate Collection Release Notes
===============================================

.. contents:: Topics

v0.3.0
======

Release Summary
---------------

Add opt-in Apprise notification support to ``certbot`` and ``certspotter``, replacing the legacy built-in Telegram and DingTalk Cert Spotter hooks. This release also hardens the ``certbot_apt`` Molecule scenario and aligns the local ``just`` tooling recipes.

Minor Changes
-------------

- Add an opt-in Apprise notification hook for Cert Spotter. The role uses an externally installed Apprise CLI with a role-managed or caller-provided notification config.
- Add opt-in Apprise notifications for Certbot renewals and renewal failures. The role uses an externally installed Apprise CLI with a role-managed or caller-provided notification config.
- Renamed the ``just ansible-collection-install`` recipe to ``just collections-install`` to match the playbook project.
- The ``certbot_apt`` Molecule scenario now dumps the certbot, Pebble and challenge test server logs when the role fails. Molecule destroys the containers after a failed sequence and the role hides the certbot output when external account binding is configured, so failures previously left only an exit code.
- The ``certbot_apt`` Molecule scenario now waits for the challenge test server and the Pebble ACME directory to answer before converging, and registers the scenario domain explicitly instead of relying on the default DNS answer. Waiting on listening ports alone let converge race the services' startup.
- The ``just collections-install`` recipe now installs the released collection from Galaxy for a consumer-style check, while ``just collections-install-local`` installs the working tree and the test-only collections and overlays the sibling ``ak1ra_lab.general`` checkout when it exists.
- The ``just typecheck``, ``just docs-lint``, ``just docs-build``, ``just ansible-lint``, and ``just molecule-*`` recipes use the local collection installed by ``just collections-install-local``.

Breaking Changes / Porting Guide
--------------------------------

- Remove the built-in ``telegram`` and ``dingtalk`` types from ``certspotter_hooks``, their per-hook ``events`` option, and ``certspotter_notify_timeout``. Use the opt-in Apprise hook for webhook notifications and ``type: custom`` for executable scripts. Before upgrading an existing host, remove the old Telegram and DingTalk entries from inventory and their deployed wrappers from ``hooks.d/``. Also remove ``lib/hook-telegram.py`` and ``lib/hook-dingtalk.py`` under ``certspotter_config_dir``.

v0.2.0
======

Release Summary
---------------

Add the ``certspotter`` role for Certificate Transparency monitoring and optional Prometheus metrics. This release also improves repeat deployments and check mode across the ACME roles and documents platform support changes for upgrades from v0.1.0.

Minor Changes
-------------

- Add the ``certspotter`` role with ``present``/``latest``/``absent`` lifecycle states and ``package``/``go_build``/``existing`` install sources, running SSLMate Cert Spotter as a hardened systemd service under a dedicated system account and dispatching alerts through a unified ``certspotter_hooks`` list (multi-channel Telegram, multi-channel DingTalk, and custom scripts) or native ``sendmail`` (``email_recipients``) with hook credentials loaded from a root-only ``EnvironmentFile``.
- Documentation linting now passes ``docs/docsite/antsibull-docs.cfg`` to antsibull-docs, which disables the default ``~/antsibull.log`` file emitter while keeping warnings on stderr.
- Enable systemd IP accounting for ``certspotter.service`` to track CT log traffic.
- Publish optional Cert Spotter metrics through Debian's Node Exporter textfile collector on a configurable systemd timer.
- The CI, docs, release and Dependabot workflows, the ``just`` recipes, pre-commit hooks, and the editor/YAML formatter scaffolding are aligned with the sibling ``general`` and ``network`` collections.
- The ``acme_dns_register`` role now persists the controller-side account registry as ``host_vars/<host>/acme_dns_credentials.yml``. The ``acme_dns_register`` and ``certbot`` roles still read an existing ``acme_dns_credentials.yaml`` from an earlier version as a fallback, so existing registrations are not repeated; when both files exist, the ``.yml`` registry takes precedence.
- The weekly ansible-core devel/milestone sanity jobs now recognize the intentional ``acmedns-auth.py.j2`` template shebang on ansible-core 2.22 and 2.23, matching the existing 2.19-2.21 sanity ignore entries.
- ``acme_dns`` now defaults to ``~/.cache/acme-dns`` on the controller for Go builds. Set ``acme_dns_go_build_base_dir`` to ``/tmp/acme-dns`` to keep using an existing cache at the previous default path.
- ``acme_dns`` validates that the server IP, zone, nameserver and administrator contact are supplied. ``certbot`` validates its timer, ``cli.ini`` and logrotate management flags as booleans.

Breaking Changes / Porting Guide
--------------------------------

- Remove Ubuntu 22.04 and 24.04 from the declared support for the existing roles. The managed-node test matrix covers Debian 12 and 13.

Bugfixes
--------

- The ``acme_dns_register`` and ``certbot`` roles now check for the persisted ``acme_dns_credentials.yml`` registry on the Ansible controller. The check previously ran on the managed host, so the controller-side registry was never found and ``certbot`` re-registered every acme-dns account on each run with ``certbot_acmedns_register=true``, including runs that only changed how certificate domains were grouped into lineages.
- ``acme_dns_register`` trims whitespace from validation domains, hides API responses from task logs and evaluates only existing accounts in check mode.
- ``acme_dns`` passes the configured ``config.cfg`` path to the systemd service so custom configuration directories work. Check mode skips compilation and service startup.
- ``cert_manager`` allows issuers to share identical managed Secret entries while still rejecting conflicting credentials and account-key name collisions. It masks sensitive task output and skips readiness waits for check-mode installs.
- ``certbot`` compares normalized, deduplicated subject alternative names to avoid unnecessary reissuance, limits the scope of external account binding arguments, and skips issuance and timer changes in check mode.

v0.1.0
======

Release Summary
---------------

Initial Galaxy release of the certificate lifecycle collection. It contains
the acme-dns, certbot and cert-manager roles migrated with history from
``ak1ra_lab.general``, their Molecule scenarios, playbooks and role
documentation.

The collection depends on ``ak1ra_lab.general >= 0.4.0``.

Major Changes
-------------

- New collection with the ``acme_dns``, ``acme_dns_register``, ``certbot`` and ``cert_manager`` roles, migrated with Git history from ``ak1ra_lab.general``. The certificate FQCNs are now ``ak1ra_lab.certificate.*``.

Minor Changes
-------------

- A local-only ``just collections-install-local`` overlay installs the unpublished sibling ``ak1ra_lab.general`` checkout for lint, mypy, docs and Molecule. tox-ansible and CI continue to resolve the published general from Galaxy.
- Added a protected release workflow that builds, imports and publishes the collection from the ``vX.Y.Z`` GitHub release tag matching ``galaxy.yml``.
- Added role argument specs and migrated the documentation site to Sphinx and antsibull-docs. Role reference pages are generated from ``meta/argument_specs.yml``; the role READMEs keep narrative and deployed artifact details.
- Added the certificate Molecule scenarios as flat, isolated scenarios (``acme_dns_register_basic``, ``certbot_apt``, ``certbot_pypi``, ``certbot_acmedns`` and ``cert_manager_render``), with controller-only coverage where no container is needed.
- Added the tox-ansible matrix for ansible-core 2.19/2.20/2.21 and the weekly devel/milestone environments, plus mypy alongside ruff and ansible-lint.
- CI and the release workflow now run ``galaxy-importer`` against the tarball produced by the build step instead of rebuilding the collection, so the artifact that is tested is the artifact that is published.
- Isolated the Molecule scenarios so each one owns its containers and the shared lifecycle and ``shared_state`` are gone.
- Migrated release notes to antsibull-changelog. ``CHANGELOG.rst`` is the canonical generated changelog.
- Moved the ``acme-dns.yaml`` and ``certbot.yaml`` playbooks and the role documentation to this collection. Certificate issuance is no longer orchestrated from ``ak1ra_lab.network.mihomo_server``; consumer playbooks compose the two collections explicitly.
- Moved the operational certificate playbooks to the separate ``ansible-playbooks-services`` repository. The collection remains the certificate role library and ships no playbooks or scripts.
- Moved the shared test-only collection requirements from ``tests/molecule/requirements.yml`` to ``tests/requirements.yml`` so ansible-lint and every tox-ansible test environment use the same file.
- Prepared the collection for Galaxy with GPL-3.0-or-later licensing, ``meta/runtime.yml`` (ansible-core >= 2.19.0), ``requirements.txt``/``meta/execution-environment.yml``, a ``build_ignore`` artifact and a build-import CI gate that checks the tarball and runs ``galaxy-importer``.
- Removed the hard-coded collection version, license and dependency assertions from CI. The release workflow already checks the release tag against ``galaxy.yml``, and ``galaxy-importer`` validates the metadata.
- Role READMEs now point to the generated variable reference instead of duplicating the ``meta/argument_specs.yml`` tables, and keep only purpose, deployed artifacts, operational notes, and examples.
- The ``just ansible-collection-install`` recipe now also installs the shared test-only collections, and the lint and Molecule recipes keep Ansible data under the repository's ``.ansible/`` directory.
- The build step now asserts that exactly one collection artifact exists and exposes its path to the importer, smoke test and publish steps.
- The collection metadata unit test no longer pins the current release version; it only checks the semantic version format.
- The collection, its roles and its Python sources are licensed under GPL-3.0-or-later. ``galaxy.yml`` and the role metadata declare that license.

Bugfixes
--------

- Excluded ``AGENTS.md``, ``justfile`` and the generated ``dist`` directory from the Galaxy artifact.
- Fixed the clean-install smoke test to look up the ``certbot`` role directly instead of matching the YAML output of ``ansible-doc --list``.
- Removed the unused ``distlib`` development dependency. It is only required by the legacy ``manifest`` key in ``galaxy.yml``, which this collection does not use.
