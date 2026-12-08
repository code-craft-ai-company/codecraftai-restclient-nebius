# Design

## Overview

`NebiusClient` is a `RestClientBase` subclass that talks to Nebius'
REST control plane. Service-account JWT exchange yields a short-lived
access token; the client transparently refreshes it. The API surface
covers conventional IaaS primitives plus native shared filesystems and
IB-enabled placement groups.

---

## Architecture

```
┌────────────────────────────────────────────────────────┐
│  codecraftai-provisioning / venues / nebius               │
└──────────┬─────────────────────────────────────────────┘
           │
           ▼
┌────────────────────────────────────────────────────────┐
│  NebiusClient                                          │
│   RestClientBase + AspectsRest                         │
│   API groups: projects, regions, images, vpcs,         │
│     subnets, security-groups, ssh-keys, disks,         │
│     placement-groups, vms, filesystems, mount-targets, │
│     tags, operations                                   │
└──────────┬─────────────────────────────────────────────┘
           │ HTTPS, JWT-exchanged bearer
           ▼
┌────────────────────────────────────────────────────────┐
│  api.nebius.cloud                                      │
└────────────────────────────────────────────────────────┘
```

---

## API Mapping (D80)

Source: github.com/nebius/api (commit `6d36425987a8`) and the REST gateway's
OpenAPI document (https://api.nebius.cloud/openapi.json).

| Group | Nebius collection | Notes |
|---|---|---|
| projects | `/iam/v1/tenants`, `/iam/v1/projects?parentId=` | tenants listed first when no tenant is given |
| regions | (none) | distinct `spec.region` of the projects |
| images | `/compute/v1/images/list-public?region=`, `/compute/v1/images?parentId=` | |
| vpcs | `/vpc/v1/pools` + `/vpc/v1/networks` | CIDR lives in a private pool `<name>-pool` |
| subnets | `/vpc/v1/subnets` | CIDR sent as the subnet's own pool; no zones |
| security_groups | `/vpc/v1/security-groups` + `/vpc/v1/security-rules` | rules are resources whose fields cannot be changed |
| ssh_keys | (none) | client-side registry → cloud-init |
| disks | `/compute/v1/disks` | attach/detach = instance `Update` |
| placement_groups | `/compute/v1/gpu-clusters` | `spec.infinibandFabric` |
| vms | `/compute/v1/instances`, `/compute/v1/platforms` | NIC security groups, disks and filesystems via `Update` |
| filesystems | `/compute/v1/filesystems` | attached to instances with a mount tag |
| mount_targets | (none) | raises `NotImplementedError` |
| tags | `PATCH` of the resource's collection | `metadata.labels` |
| operations | `<collection>/operations/{id}` | done when `status` is set |

Wire helpers live in `nebiuswire.py` (resource envelope, Operation parsing,
`X-ResetMask`); collection helpers (list/get/get-by-name/start an operation/
delete-and-wait) in `apigroups/groupsupport.py`. Updates read the resource,
change its `spec`/`metadata.labels` and `PATCH` it back with
`metadata.resourceVersion`, sending `X-ResetMask` when a list is emptied.
Multi-step creates (pool + network, group + rules) delete what they created
when a later step fails.

---

## Data Model

`model/`: `nebiusproject.py`, `nebiusregion.py`, `nebiusimage.py`,
`nebiusvpc.py`, `nebiussubnet.py`, `nebiussecuritygroup.py`,
`nebiussshkey.py`, `nebiusdisk.py`, `nebiusplacementgroup.py`,
`nebiusvm.py`, `nebiusfilesystem.py`, `nebiusmounttarget.py`,
`nebiusoperationresult.py`, `nebiustaskhandle.py`, `nebiussecurityrule.py`.

`specs/`: matching `*spec.py` request payloads.

Exceptions: `NebiusAuthenticationError`, `NebiusCidrValidationError`,
`NebiusAcceleratorNotAvailableError`.

---

## Module Layout

```
source/packages/ccai/restclient/nebius/
├── nebiusclient.py
├── aspectsnebius.py
├── apigroups/
├── model/
├── specs/
└── exceptions/
```

---

## See Also

- `codecraftai-restclient-base/specs/restapigroup-enhancements/`
- `codecraftai-provisioning/specs/venue-nebius/`
- `codecraftai-credentials/specs/nebius-credentials/`

---

## Testing Strategy

Example-based tests cover JWT exchange, token refresh on expiry,
idempotent create patterns, VM launch happy path, filesystem +
mount-target lifecycle, and HTTP-error reclassification.
`test_nebiusapi.py` pins every request and response shape to the public
API (D80).

Property-based tests (hypothesis) are **required** for:
1. **Paging cursor traversal** across all `list_*` endpoints.
2. **URL composition** — per-segment encoding, empty/`None` rejection.
3. **Idempotent retry semantics** within and beyond budget.
4. **CIDR containment** between VPC and subnet.
5. **`NebiusTaskHandle.wait`** terminal-state correctness against arbitrary
   monotonic mock status streams.
