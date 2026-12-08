=========================================
Code Craft AI Interop - Nebius
=========================================

The ``codecraftai-restclient-nebius`` package is the venue-specific REST client for Nebius, a
GPU-focused European cloud whose API exposes first-class InfiniBand-enabled placement
groups and a native shared-filesystem service suitable for distributed-training workloads.
Nebius shares enough of its shape with conventional IaaS providers to slot into the
neutral ``CloudProvisioner`` model defined in ``codecraftai-provisioning`` while adding the
GPU/RDMA dimensions covered by ``CloudAcceleratorSpec`` and ``CloudInterconnect``.

Highlights
==========

- ``NebiusClient`` — a ``RestClientBase`` subclass for the Nebius AI Cloud REST gateway (``https://api.nebius.cloud``) covering tenant/project enumeration, networks (VPC), subnets, security groups with their security rules, and image lookup.
- Instance and storage lifecycle — instance launch/inspect/start/stop/terminate, security groups on the instance's network interface, disk provisioning and attach/detach, shared filesystems attached to instances.
- GPU clusters — exposed under the historical "placement group" name, created with their InfiniBand fabric; an instance joins one at launch.
- Typed task handles — every mutation returns a Nebius ``Operation``; long-running calls return a typed ``NebiusTaskHandle`` that polls the operation on its resource collection.
- Aspects-driven transport — every behaviour-bearing call accepts ``aspects: Optional[AspectsNebius] = None`` (``None`` applies the constructor's aspects, default ``DEFAULT_NEBIUS_ASPECTS``); credentials enter as typed ``NebiusServiceAccountCredential`` instances from ``codecraftai-credentials``.

API Source
==========

Requests and responses follow the public Nebius API definitions:

- Protocol buffers: https://github.com/nebius/api (``nebius/compute/v1``, ``nebius/vpc/v1``, ``nebius/iam/v1``, ``nebius/common/v1``), checked at commit ``6d36425987a8``.
- REST mapping: the gateway's OpenAPI document, https://api.nebius.cloud/openapi.json, and https://docs.nebius.com/rest-api.
- Conventions taken from the nebius/api README: camelCase JSON, int64 values as strings, ``X-ResetMask`` on ``Update``, ``X-Idempotency-Key`` on every mutation (the client sends a fresh UUID per call and reuses it when it re-sends after a token refresh), and operations that are done once their ``status`` is set.

Authentication (``NebiusServiceAccountCredential``, codecraftai-credentials 1.6.0 or later):

- Service-account key (``service_account_id``, ``public_key_id``, ``private_key`` PEM): for every token exchange the client signs a new RS256 JWT (``kid`` = key ID, ``iss`` = ``sub`` = service account ID, ``aud`` ``token-service.iam.new.nebiuscloud.net``, one-minute lifetime) and exchanges it at ``https://auth.eu.nebius.com/oauth2/token/exchange`` (nebius/api README, "Service Account Authentication"; SDK ``nebius/base/service_account/service_account.py``). The access token is cached until shortly before ``expires_in`` and re-minted once after a 401. Signing uses ``cryptography``.
- Token only: the token is a static IAM access token (valid 12 hours) sent as the bearer token. There is no exchange, and a 401 is final.

What maps differently from earlier releases:

- A network has no CIDR of its own. ``vpcs.create`` creates a private IPv4 pool (``<name>-pool``) holding ``ipv4_cidr_block`` and a network using it. ``vpcs.delete`` removes both.
- Subnets have no zones, so ``NebiusSubnetSpec.zone_id`` is not sent. The subnet CIDR is sent as the subnet's own pool.
- Security rules are separate resources, and none of their fields can be changed. ``security_groups.set_rules`` keeps the matching rules, creates the missing ones, then deletes the others. A flat ``from_port``/``to_port`` range becomes a port list of at most 8 ports (no range or the full range means all ports).
- Nebius has no SSH-key resource. ``ssh_keys`` is a registry inside the client. ``vms.launch`` writes the registered keys into the cloud-init user data as ``ssh_authorized_keys``.
- Nebius has no mount targets. ``mount_targets`` raises ``NotImplementedError``. Use ``vms.attach_filesystem(vm_id=..., filesystem_id=..., mount_tag=...)`` and mount with ``mount -t virtiofs <mount_tag> <path>`` in the guest.
- Nebius has no regions service. ``regions.list`` returns the distinct regions of the visible projects, and ``images.list`` takes ``region=`` (public images) or ``project_id=``.
- Disk attach/detach, instance security groups and labels (``tags.apply``) are instance or resource ``Update`` calls. The client reads the resource and sends a minimal ``PATCH``: ``id``, ``parentId``, ``resourceVersion`` and the changed fields only. ``cloudInitUserData`` is never echoed.
- Attaching a filesystem, or detaching a disk or filesystem, needs a stopped VM (docs.nebius.com compute/storage). A running VM is an error unless the caller passes ``stop_if_running=True``. For a new VM, pass ``secondary_disk_ids`` and ``filesystems`` to ``vms.launch`` instead. Only ``READ_WRITE`` attachments exist, so ``read_only=True`` is rejected.
- SSH keys go to the image's default user as top-level ``ssh_authorized_keys``. With ``NebiusVmSpec.ssh_user`` they go to a ``users:`` entry instead, as in the Nebius docs; that user gets passwordless sudo only with ``ssh_user_sudo=True``.

Repository Structure
====================

- ``development/`` - Runtime environment scripts.
- ``repository-setup/`` - Repository homing and setup scripts.
- ``source/packages/ccai/restclient/nebius/`` - Package source code.
- ``source/testroots/testbase/ccai/tests/restclient/nebius/`` - TestBase test roots.
- ``specs/`` - Requirements, design, and task documentation (Kiro-style).
- ``userguide/`` - Standards, conventions, and documentation.

Environment Setup
=================

When working in a Codex container:

.. code-block:: bash

   ./development/setup-agent-container

For local development:

.. code-block:: bash

   ./repository-setup/rehome-repository
   ./development/setup-environment

Running Tests
=============

.. code-block:: bash

   source .venv/bin/activate
   testbase testing run --root ./source/testroots/testbase --includes=testbase.ccai.tests

Standards and Conventions
=========================

- Naming conventions: ``userguide/10-02-naming-conventions.rst``
- Code organization: ``userguide/10-01-code-organization.rst``
- Coding standards: ``userguide/10-00-coding-standards.rst``

Additional Resources
====================

- User guide entry point: ``userguide/userguide.rst``
