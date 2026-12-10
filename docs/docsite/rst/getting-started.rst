.. _ansible_collections.ak1ra_lab.certificate.docsite.getting-started:

Getting started
===============

Install the collection
----------------------

Create a ``requirements.yml`` in the consuming repository:

.. code-block:: yaml

   ---
   collections:
     - name: ak1ra_lab.certificate
       version: ">=0.3.0"

Install into the project-local collections path:

.. code-block:: shell

   ansible-galaxy collection install -r requirements.yml -p ./.ansible/collections

Galaxy resolves ``ak1ra_lab.general >= 0.4.0``, ``community.general``, and
``kubernetes.core`` from ``galaxy.yml`` automatically.

For local development, ``just collections-install-local`` installs this
checkout, its Galaxy dependencies, and the shared test-only collections into
``.ansible/collections`` for lint, mypy, and docs. It overlays the sibling
``ak1ra_lab.general`` checkout when it exists; set ``GENERAL_COLLECTION`` to
use another path. ``just collections-install`` installs the released
collection from Galaxy for a consumer-style check. tox-ansible and CI resolve
the published general from Galaxy.

Requirements
------------

- Controller: ``ansible-core >= 2.19.0``; tested with 2.19, 2.20, and 2.21
  plus the weekly ``devel``/``milestone`` builds.
- Controller Python ``>= 3.11``; tested with 3.11, 3.12, and 3.13.
  ansible-core 2.20 and 2.21 additionally support Python 3.12-3.14.
- Managed nodes: Debian 12 (target Python 3.11) and Debian 13 (target Python
  3.13). The certificate roles and their Molecule scenarios are tested on
  those images and use the managed node's ``/usr/bin/python3``.
- Controller Python: ``kubernetes`` for ``cert_manager`` (see
  ``requirements.txt``).
- Collections: ``ak1ra_lab.general >= 0.4.0``, ``community.general >= 8.0.0``,
  ``kubernetes.core >= 6.0.0``. ``ansible-galaxy`` resolves them from
  ``galaxy.yml``.

Role documentation
------------------

The role argument specs in ``roles/<role>/meta/argument_specs.yml`` are the
canonical variable reference, and :doc:`collection_index` renders them as the
generated role reference. Role READMEs keep purpose, deployed artifacts, and
examples; they do not duplicate the variable tables.

Upgrading from 0.1.x
--------------------

- The roles declare support for Debian 12 and 13. This release removes Ubuntu
  22.04 and 24.04 from the supported platform metadata.
- ``acme_dns_register`` writes ``acme_dns_credentials.yml`` on the controller.
  The registration and Certbot roles can reuse accounts from the previous
  ``acme_dns_credentials.yaml``. Update external consumers to read ``.yml``
  after the registration role has written it.

See :doc:`changelog` for the full release notes.

Next steps
----------

- :doc:`architecture` for how the roles compose.
- :doc:`playbooks` for the operational playbooks in
  ``ansible-playbooks-services``.
- :doc:`collection_index` for the generated role reference.
