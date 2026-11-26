# acme_dns_register

> The canonical variable reference is generated from
> [`meta/argument_specs.yml`](meta/argument_specs.yml) in the collection documentation.

Registers one [acme-dns](https://github.com/acme-dns/acme-dns) account per
**validation domain**, persists the resulting domain -> account mapping to a
host_vars directory, and creates the required `_acme-challenge` CNAME records.

Registration runs on the managed host (it needs access to the acme-dns API).
The host_vars registry is read from and written to the Ansible controller, and
the Cloudflare/manual CNAME tasks also run there (`delegate_to: localhost`).

A validation domain is the ACME identifier with any leading `*.` removed:

- `example.com` and `*.example.com` share one account and one
  `_acme-challenge.example.com` CNAME.
- `www.example.com` gets its own account and its own
  `_acme-challenge.www.example.com` CNAME.

Each acme-dns account can hold two TXT values (one for a base domain and one
for its wildcard). That is a limit of the acme-dns server, not of ACME; a
certificate can contain many validation domains as long as each one has an
account.

## Behavior

1. Normalizes the requested ACME domains by stripping leading `*.` and
   deduplicating the result.
2. Reuses accounts from the role inputs and the persisted registry in
   `<credentials_dir>/acme_dns_credentials.yml` (falling back to an existing
   `acme_dns_credentials.yaml` from an earlier version); registers missing
   domains with `POST /register`. When both files exist, the `.yml` registry
   wins. The `.yaml` name is only a migration fallback for registries written
   by `ak1ra_lab.general` 0.3.x; once a run has written
   `.yml`, the old file is no longer read and can be removed manually.
3. Persists the complete registry to
   `<credentials_dir>/acme_dns_credentials.yml` (mode `0600`):

   ```yaml
   acme_dns_register_server_url: https://auth.example.com
   acme_dns_register_accounts:
     example.com:
       username: ...
       password: ...
       subdomain: ...
       fulldomain: ...
     www.example.com:
       username: ...
       password: ...
       subdomain: ...
       fulldomain: ...
   ```

4. When a Cloudflare token is available, reconciles one CNAME per validation
   domain, pointing at that domain's own fulldomain.
5. Without a Cloudflare token, displays the required CNAME records after a
   fresh registration and optionally waits for the operator
   (`acme_dns_register_manual_prompt: false` disables the prompt).

Wildcard identifiers use the same `_acme-challenge.<base>` record as the base
domain; the two values coexist in the same account's two TXT slots.

## Cloudflare zones

The Cloudflare zone for a domain is selected in this order:

1. `acme_dns_register_cloudflare_zones[<validation domain>]`
2. `acme_dns_register_cloudflare_zone`
3. The last two labels of the validation domain

Set the mapping explicitly for public suffixes such as `example.co.uk`, or for
domains that span several zones.

## Facts

After the role runs the play has:

- `acme_dns_register_effective_server_url` - the resolved acme-dns server URL
- `acme_dns_register_effective_accounts` - the effective domain -> account
  mapping, including accounts registered during this run
- `acme_dns_register_new_domains` - domains registered during this run
- `acme_dns_register_newly_registered` - true when the list is non-empty

The role also sets `acme_dns_register_server_url` and
`acme_dns_register_accounts` for callers that pass their inputs as play vars.
When the role is invoked with `include_role`/`import_role` and `vars:` (role
parameters), Ansible gives those parameters precedence over `set_fact` inside
the role, so the input-named facts cannot be relied on for the result. Read the
`effective_*` facts in that case; `ak1ra_lab.certificate.certbot` does so.

## Example Playbook

```yaml
---
- name: Register acme-dns accounts
  hosts: web
  gather_facts: false
  become: false
  roles:
    - role: ak1ra_lab.certificate.acme_dns_register
      vars:
        acme_dns_register_server_url: https://auth.acme-dns.example.com:6443
        acme_dns_register_acme_domains:
          - example.com
          - "*.example.com"
          - www.example.com
        acme_dns_register_cloudflare_zone_token: "{{ vault_cloudflare_zone_token }}"
```

The role is idempotent on re-runs and supports `--check` (check mode skips
remote account registration and only evaluates CNAMEs for accounts already
present in the registry).

## Notes

- Registration happens once per validation domain; re-runs with the persisted
  registry skip existing accounts. The default registry directory is
  `<playbook_dir>/host_vars/<inventory_hostname>`. Ansible auto-loads that
  directory, but the role also includes the file explicitly (under a private
  variable): callers pass the role inputs as `include_role` `vars:` (role
  parameters), which outrank auto-loaded host_vars, so relying on auto-loading
  alone would re-register already persisted domains. A custom credentials
  directory uses the same include path.
- With a Cloudflare token, CNAME records are reconciled on every run, so
  adding a validation domain later only requires re-running the role.
- Without a Cloudflare token, the manual prompt is unsuitable for
  non-interactive runs; create the CNAMEs by another mechanism and disable the
  prompt.
- The role is additive: removing a validation domain from the requested list
  does not delete its persisted account or Cloudflare CNAME. Remove those
  deliberately after the dependent certificates no longer renew.
- Credential handling is marked `no_log`; keep `-v` runs out of shared logs.
