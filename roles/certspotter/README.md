# certspotter

> The canonical variable reference is generated from
> [`meta/argument_specs.yml`](meta/argument_specs.yml) in the collection documentation.

Deploys [SSLMate Cert Spotter](https://github.com/SSLMate/certspotter) as a
hardened `systemd` service to monitor public Certificate Transparency (CT) logs
and dispatch alerts when matching certificates or monitoring errors occur.

## How It Works

1. Provides the `certspotter` binary from the Debian `apt` package by default
   (`certspotter_install_source: package`, `/usr/bin/certspotter`), builds a
   static upstream release binary on `localhost` via
   `ak1ra_lab.general.go_build` (`certspotter_install_source: go_build`,
   `/usr/local/bin/certspotter`), or uses a pre-installed executable
   (`certspotter_install_source: existing` + `certspotter_bin`).
2. Creates a dedicated system user and group (`certspotter:certspotter`) along
   with its state and cache directories.
3. Renders `watchlist` (and optionally `email_recipients`), deploys shared
   hook engines into `lib/`, deploys thin wrappers or custom scripts into
   `hooks.d/`, and writes all hook credentials and channel configs to a `0600`
   `root:root` `.env` file loaded by systemd via `EnvironmentFile=`.
4. Deploys `/etc/systemd/system/certspotter.service` (overriding any
   package-shipped unit), enables it, and starts it.
5. Removes the service, unit, config, state/cache directories, service account,
   and role-managed package or binary when `certspotter_state: absent`.

## Lifecycle and Install Sources

`certspotter_state` (`present` | `latest` | `absent`) and
`certspotter_install_source` (`package` | `go_build` | `existing`) are
orthogonal:

- **`package` (default)**: installs the Debian package (Debian 12 ships
  `0.16.0`, Debian 13 ships `0.18.0`). `certspotter_state: latest` upgrades the
  package within the current Debian release without unexpected upstream breaking
  changes.
- **`go_build`**: builds upstream `v0.26.2` (or any pinned tag) on the
  controller. Choose this when you want newer upstream features such as signed
  log list verification (`v0.25.0`), precertificate deduplication and temporary
  hook files under `-no_save` (`v0.24.0`), or log rate-limit handling
  (`v0.23.0`). Pinning an explicit tag is recommended; set
  `certspotter_go_build_repo_version: latest` only if you intentionally want to
  resolve the highest upstream `v*` tag (upstream `0.x` releases may change CLI
  flags or Go toolchain requirements).
- **`existing`**: validates that `certspotter_bin` exists and is executable, and
  manages only configuration, hooks, and the systemd unit. Upgrades and removal
  of the external binary remain outside the role's scope.

## CT Log Traffic

Cert Spotter continuously downloads entries from multiple public CT logs.
Bandwidth usage can be substantial even with a small watchlist, since the
domain filter is applied locally after entries are downloaded. The default
`certspotter_start_at_end: true` skips historical entries when a log is first
tracked. Ongoing downloads and catch-up after downtime can still use
significant bandwidth.

The role enables `IPAccounting=yes` in `certspotter.service`. On hosts with
systemd IP accounting support, check the service's ingress and egress byte
counters with:

```sh
systemctl show certspotter.service -p IPIngressBytes -p IPEgressBytes
```

## Prometheus Metrics

On Debian, enable the experimental
[`certspotter-metrics`](https://github.com/SSLMate/certspotter/blob/master/man/certspotter-metrics.md)
collector with the following role variables. Use Cert Spotter v0.25.0 or later.

```yaml
certspotter_install_source: go_build
certspotter_metrics_enabled: true
```

The role builds both binaries from the same upstream release and installs
them in `certspotter_install_dir` by default. It installs and starts Debian's
`prometheus-node-exporter` package and enables
`certspotter-metrics.timer`. The timer runs every five minutes by default.
Set `certspotter_metrics_on_calendar` to a systemd calendar expression such as
`hourly` to change the schedule. The oneshot service reads
`certspotter_state_dir` and atomically writes
`/var/lib/prometheus/node-exporter/certspotter.prom` for the package's
default textfile collector. Prometheus can scrape the existing Node Exporter
`/metrics` endpoint on port 9100 with the package defaults. If you customize
Node Exporter, keep the textfile collector enabled and pointed at this
directory.

The per-log download backlog is
`certspotter_log_max_sth_size - certspotter_log_download_position`.
The upstream metric names and semantics may change while the collector is
experimental.

## Notification Channels

External webhook and custom script hooks are declared as a unified list of
dicts in `certspotter_hooks`. Multiple hooks of the same `type` are supported
(for example separate bots or event routing via per-hook `events`), and each
built-in hook fans out across all configured `channels` without aborting on an
individual channel failure.

- **Apprise (`certspotter_notify_enabled: true`)**. The built-in
  `hooks.d/10-apprise` hook uses the global notification event filter and host
  label. Install Apprise 2.x on the target with
  `ak1ra_lab.general.pyproject_install` or another installer before enabling
  notifications. The default CLI path is `/var/lib/apprise/venv/bin/apprise`,
  overridable with `certspotter_notify_apprise_bin`. Use a different name for
  other hooks when the built-in Apprise hook is enabled.
  - Supply `certspotter_notify_apprise_urls` to render
    `/etc/certspotter/apprise.yml` with `0640 root:certspotter` permissions.
    For a custom location, provision its parent directory if it is outside
    the role-managed directories.
    To supply an existing configuration, leave the URL list empty and set
    `certspotter_notify_apprise_config` to a file readable by the service user.
    Store external files outside the role's config, state and cache directories
    so they survive teardown.
  - Use tags to select destinations from an existing config. The hook passes
    the message body over stdin and uses Apprise's memory storage mode under the
    hardened service. Its wall-clock timeout is independent of the Telegram
    and DingTalk hooks' network timeout.
- **Telegram Bot (`type: telegram`)**: zero-dependency Python 3 stdlib engine
  at `lib/hook-telegram.py` invoked by `hooks.d/<name>`. Sends HTML-formatted
  alerts to one or more `(chat_id, thread_id)` channels sharing a `bot_token`,
  with optional per-channel `disable_notification` / `disable_web_page_preview`
  overrides and custom `api_base_url`.
- **DingTalk Webhook Bot (`type: dingtalk`)**: zero-dependency Python 3 stdlib
  engine at `lib/hook-dingtalk.py` invoked by `hooks.d/<name>`. Sends Markdown
  alerts to one or more robot channels, each with its own `webhook_url`,
  optional HMAC-SHA256 `secret`, `keyword`, `at_mobiles`, and `is_at_all`.
- **Custom Hooks (`type: custom`)**: deploys an executable script into
  `hooks.d/<name>` from either a controller file path (`src`, relative or
  absolute) or inline `content`, with optional `env` secrets written into
  `certspotter_env_file`. Set `state: absent` on an entry to remove it.
- **Native Email (`email_recipients` / `sendmail`)**: configured via
  `certspotter_email_recipients` and delivered by the host's `/usr/sbin/sendmail`
  provider (managed separately by a host-level mail role such as `msmtp-mta`,
  `postfix`, or `dma`):
  - With `msmtp-mta` and a `0640 root:msmtp` `/etc/msmtprc`, set
    `certspotter_supplementary_groups: ["msmtp"]`.
  - With a setgid local MTA (`postfix` `postdrop` or `dma`), set
    `certspotter_no_new_privileges: false` so `sendmail` can write to its mail
    spool.
- **Proxies and global env**: pass `HTTP_PROXY`, `HTTPS_PROXY`, `NO_PROXY`, or
  other shared environment variables via `certspotter_extra_env`.

## Requirements

Apprise notifications require Python 3 and an externally installed Apprise 2.x CLI.

- For `certspotter_install_source: package`: Debian 12 or 13 managed node.
- For `certspotter_install_source: go_build`: `go` on the controller (`go_build`
  fails immediately if missing; upstream `v0.25.0+` declares `go 1.25.0` or
  newer in `go.mod`, handled automatically by Go 1.21+ `GOTOOLCHAIN=auto`).
- For `certspotter_install_source: existing`: an executable `certspotter` binary
  at `certspotter_bin`.
- The managed node must run `systemd` and have `/usr/bin/python3` available
  (standard on Debian 12/13) when Telegram or DingTalk hooks are configured.
- Outbound HTTPS access to CT logs and configured webhook endpoints (optionally
  via `HTTPS_PROXY` in `certspotter_extra_env`).

## Deployed Artifacts

| Path | Owner / Mode | Purpose |
| --- | --- | --- |
| `/usr/bin/certspotter` or `/usr/local/bin/certspotter` | `root:root` `0755` | `certspotter` binary (`package`, `go_build`, or `certspotter_bin`) |
| `/etc/certspotter/watchlist` | `root:root` `0644` | Monitored domains (`.example.com` for tree, `example.com` for exact host) |
| `/etc/certspotter/email_recipients` | `root:root` `0644` | Native `sendmail` recipients (removed when `certspotter_email_recipients` is empty) |
| `/etc/certspotter/certspotter.env` | `root:root` `0600` | Systemd `EnvironmentFile=` holding namespaced hook secrets and options |
| `/etc/certspotter/lib/` | `root:root` `0755` | Hook engines for enabled Telegram, DingTalk and Apprise notifications |
| `/etc/certspotter/hooks.d/` | `root:root` `0755` | Per-hook wrappers and custom executable scripts |
| `/etc/systemd/system/certspotter.service` | `root:root` `0644` | Hardened systemd unit |
| `/var/lib/certspotter` | `certspotter:certspotter` `0750` | Persistent CT log checkpoints, error logs, and saved certificates |
| `/var/cache/certspotter` | `certspotter:certspotter` `0750` | Downloaded CT log list cache |

## Example Playbook

```yaml
---
- name: Deploy Cert Spotter CT monitor
  hosts: monitoring
  gather_facts: true
  become: true
  roles:
    - role: ak1ra_lab.certificate.certspotter
      vars:
        certspotter_watchlist:
          - .example.com
          - example.org
        certspotter_email_recipients:
          - security@example.com
        certspotter_supplementary_groups:
          - msmtp
        certspotter_hooks:
          - name: 10-telegram-ops
            type: telegram
            events:
              - discovered_cert
              - error
            telegram:
              bot_token: "{{ vault_certspotter_telegram_bot_token }}"
              channels:
                - chat_id: "-1001234567890"
                  thread_id: "42"
                - chat_id: "-1009876543210"
                  disable_notification: true
          - name: 20-dingtalk-sec
            type: dingtalk
            dingtalk:
              channels:
                - webhook_url: "{{ vault_certspotter_dingtalk_webhook_url }}"
                  secret: "{{ vault_certspotter_dingtalk_secret }}"
                  at_mobiles:
                    - "13800138000"
                - webhook_url: "{{ vault_certspotter_dingtalk_ops_webhook_url }}"
                  keyword: CT-ALERT
          - name: 90-custom
            type: custom
            src: files/certspotter-custom.sh
            env:
              CUSTOM_API_TOKEN: "{{ vault_custom_api_token }}"
```

The role is idempotent on re-runs and supports `--check` (check mode skips
service start and, for `go_build`, skips copying the binary when it has not yet
been built on the controller).

## Teardown

Apply the role with `certspotter_state: absent` (keeping the matching
`certspotter_install_source` and any custom path overrides):

```yaml
---
- name: Remove Cert Spotter
  hosts: monitoring
  gather_facts: true
  become: true
  roles:
    - role: ak1ra_lab.certificate.certspotter
      vars:
        certspotter_state: absent
```

Setting `certspotter_metrics_enabled: false` or `certspotter_state: absent`
removes the role-managed metrics timer, service, binary, and textfile.
Node Exporter stays installed for other collectors.

The caller manages the Apprise installation lifecycle.
