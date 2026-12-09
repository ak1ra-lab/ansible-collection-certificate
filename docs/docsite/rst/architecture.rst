.. _ansible_collections.ak1ra_lab.certificate.docsite.architecture:

Architecture
============

The collection separates certificate issuance from certificate consumption.
Role argument specs define narrow variable contracts; consumer playbooks
compose the roles in the order their infrastructure requires.

The role argument specs in ``roles/<role>/meta/argument_specs.yml`` are the
canonical variable reference, and :doc:`collection_index` renders them as the
generated role reference. Role READMEs keep purpose, deployed artifacts, and
examples; they do not duplicate the variable tables.

Role families
-------------

.. list-table::
   :header-rows: 1
   :widths: 30 70

   * - Role
     - Responsibility
   * - ``acme_dns``
     - Deploy an acme-dns server (Go binary built on the controller, config,
       systemd unit, service account).
   * - ``acme_dns_register``
     - Register one acme-dns account per validation domain, persist the
       registry, and publish ``_acme-challenge`` CNAMEs.
   * - ``certbot``
     - Obtain and renew certificates with certbot from apt, PyPI, or an
       external binary.
   * - ``cert_manager``
     - Install cert-manager and declare ACME ``ClusterIssuer`` resources with
       solver or EAB credentials.
   * - ``certspotter``
     - Deploy SSLMate Cert Spotter from the Debian package, ``go_build``, or an
       existing binary as a hardened systemd service with Apprise,
       custom hooks, or native ``sendmail`` alerts.

acme-dns flow
-------------

``acme_dns`` owns the server side: it builds acme-dns with
``ak1ra_lab.general.go_build`` on the controller, installs the binary and
configuration, and runs the service. Parent-zone NS/glue delegation is outside
the role.

``acme_dns_register`` owns the client registration side. It runs registration
on the managed host (which needs access to the acme-dns API), writes the
domain-to-account registry on the controller, and creates CNAME records through
Cloudflare or a manual prompt.

certbot flow
------------

``certbot`` only obtains certificates. Services that consume them (nginx,
mihomo, ...) are configured by their own roles and reload after renewal through
``certbot_deploy_hooks`` or a certificate's own ``deploy_hooks``. DNS-01 is the
primary challenge type; HTTP-01 is available for hosts without DNS API access.

cert-manager flow
-----------------

``cert_manager`` deliberately does not create ``Ingress`` or ``Certificate``
resources. Applications or their Helm/GitOps owners create those, usually by
annotating an Ingress with ``cert-manager.io/cluster-issuer``. The role can
install or upgrade the controller, then declares ``ClusterIssuer`` resources
and only the solver/EAB secrets that carry credentials.

certspotter flow
----------------

``certspotter`` monitors public Certificate Transparency logs for a watchlist
of domains. It installs the Debian package by default or builds upstream on the
controller with ``ak1ra_lab.general.go_build``, runs ``certspotter.service``
under a dedicated system account, and deploys the Apprise hook and custom
scripts under ``hooks.d``. Apprise reads its own configuration file. Custom
scripts can receive secrets via a root-only ``0600`` ``EnvironmentFile``. Host mail
delivery (such as ``msmtp-mta``) remains outside the role and integrates
through ``certspotter_email_recipients`` and
``certspotter_supplementary_groups``.

Cert Spotter continuously downloads CT log entries from multiple sources and
can use substantial bandwidth. The default ``certspotter_start_at_end``
skips historical entries for newly tracked logs. The systemd unit enables
``IPAccounting=yes`` to track traffic for the service.

On Debian, ``certspotter_metrics_enabled`` builds the experimental
``certspotter-metrics`` command alongside Cert Spotter from the same upstream
release. A systemd timer publishes CT log progress in Debian's default Node
Exporter textfile collector directory. The timer runs every five minutes by
default and accepts a systemd calendar expression via
``certspotter_metrics_on_calendar``.

Composition
-----------

A consumer playbook might apply ``acme_dns`` on the DNS host,
``acme_dns_register`` on the controller, then ``certbot`` on an application
host. A Kubernetes consumer instead applies ``cert_manager`` once against the
cluster and leaves per-application certificates to the application manifests.
