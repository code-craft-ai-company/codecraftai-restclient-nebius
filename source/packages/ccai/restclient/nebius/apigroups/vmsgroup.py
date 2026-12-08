"""
    .. module:: vmsgroup
        :platform: Darwin, Linux, Unix, Windows
        :synopsis: Module that contains the :class:`VmsGroup` api group
                   exposing the Nebius virtual-machine lifecycle endpoints.

    .. moduleauthor:: Myron Walker <myron.walker@gmail.com>
"""

__author__ = "Myron Walker"
__copyright__ = "Copyright 2026, Code Craft AI LLC"
__credits__ = []


import copy
import json
import logging
import os
import re

from typing import Any, Callable, Dict, List, Optional, Tuple

from ccai.errors.exceptions import SemanticError

from ccai.restclient.base.restapigroup import RestApiGroup

from ccai.restclient.nebius.aspectsnebius import (
    AspectsNebius
)
from ccai.restclient.nebius.apigroups.groupsupport import (
    created_resource_id,
    get_resource, get_resource_by_name, is_not_found, list_resources,
    raise_for_status, start_operation, wait_for_success
)
from ccai.restclient.nebius.exceptions.nebiusexceptions import (
    NebiusAcceleratorNotAvailableError, NebiusApiError
)
from ccai.restclient.nebius.model.nebiusoperationresult import (
    NebiusOperationResult
)
from ccai.restclient.nebius.model.nebiustaskhandle import NebiusTaskHandle
from ccai.restclient.nebius.model.nebiusvm import NebiusVm
from ccai.restclient.nebius.nebiusurl import compose_leaf
from ccai.restclient.nebius.nebiuswire import (
    RESET_MASK_HEADER, new_metadata, parse_operation, section_of,
    update_body_of
)
from ccai.restclient.nebius.specs.nebiusvmspec import NebiusVmSpec
from ccai.restclient.nebius.apigroups.disksgroup import disk_type_of


DEFAULT_NETWORK_INTERFACE_NAME = "eth0"

# The only attach mode Nebius supports for disks and filesystems
# (docs.nebius.com compute/storage/use.md: "The only supported value is
# READ_WRITE").
ATTACH_MODE_READ_WRITE = "READ_WRITE"

# InstanceStatus.InstanceState names (compute/v1/instance.proto).
INSTANCE_STATE_RUNNING = "RUNNING"
INSTANCE_STATE_STOPPED = "STOPPED"

# gRPC FAILED_PRECONDITION, carried by the "VM must be stopped" error.
GRPC_FAILED_PRECONDITION = 9
DEFAULT_BOOT_DISK_TYPE = "NETWORK_SSD"

# Longest mount tag AttachedFilesystemSpec accepts (instance.proto).
MOUNT_TAG_MAX_LENGTH = 37

# Keys of NebiusVmSpec.metadata that carry the cloud-init user data.
_USER_DATA_KEYS = ("user-data", "user_data")

# A cloud-config document that already sets top-level ssh_authorized_keys.
_TOP_LEVEL_SSH_KEYS = re.compile(r"^ssh_authorized_keys\s*:", re.MULTILINE)
_TOP_LEVEL_USERS = re.compile(r"^users\s*:", re.MULTILINE)

# A user name cloud-init can create; root and admin are reserved by Nebius
# (docs.nebius.com compute/virtual-machines/manage.md).
_SSH_USER_NAME = re.compile(r"[a-z_][a-z0-9_-]{0,31}")
_RESERVED_SSH_USERS = frozenset({"root", "admin"})

# Update signature: change the instance spec in place and report whether it
# changed and which reset mask (or None) the update needs.
SpecChange = Callable[[Dict[str, Any]], Tuple[bool, Optional[str]]]


def _checked_id_list(*, values: Any, param_name: str,
                     kind: str = "security-group") -> List[str]:
    """
        Check a list of resource identifiers (security groups by default)
        and copy it.

        :param values: The value to check.
        :param param_name: The parameter name used in the error message.
        :param kind: The kind of identifier, for the error message.

        :returns: A new list of the identifiers, order kept.

        :raises: :class:`SemanticError` when the value is not a list or tuple
            of non-empty strings.
    """
    if not isinstance(values, (list, tuple)):
        err_msg = "'{}' must be a list of {} ids, got {}.".format(
            param_name, kind, type(values).__name__)
        raise SemanticError(err_msg)

    bad_entries: List[str] = []
    for index, value_id in enumerate(values):
        if not isinstance(value_id, str) or len(value_id) == 0:
            bad_entries.append("    [{}]: {!r}".format(index, value_id))

    if len(bad_entries) > 0:
        err_msg_lines = [
            "'{}' entries must be non-empty strings.".format(param_name)
        ]
        err_msg_lines.append("INVALID ENTRIES:")
        err_msg_lines.extend(bad_entries)
        err_msg = os.linesep.join(err_msg_lines)
        raise SemanticError(err_msg)

    rtnval = list(values)
    return rtnval


def _reject_read_only(*, read_only: Any) -> None:
    """
        Reject a read-only attachment request.

        :param read_only: The caller's ``read_only`` argument.

        :returns: ``None``.

        :raises: :class:`SemanticError` when ``read_only`` is not ``False``:
            Nebius supports only ``READ_WRITE`` attachments (docs.nebius.com
            compute/storage/use.md).
    """
    if read_only is not False:
        raise SemanticError(
            "Nebius supports only READ_WRITE attachments for disks and "
            "shared filesystems (docs.nebius.com compute/storage/use.md); "
            "read_only=True cannot be honoured.")
    return


def _check_mount_tag(*, mount_tag: Any, param_name: str) -> None:
    """
        Check a filesystem mount tag (AttachedFilesystemSpec.mount_tag:
        required, at most 37 characters).

        :param mount_tag: The value to check.
        :param param_name: The parameter name used in the error message.

        :returns: ``None``.

        :raises: :class:`SemanticError` when the tag is not a 1..37 character
            string.
    """
    if not isinstance(mount_tag, str) or len(mount_tag) == 0 or \
            len(mount_tag) > MOUNT_TAG_MAX_LENGTH:
        raise SemanticError("'{}' must be a string of 1..{} characters.".format(
            param_name, MOUNT_TAG_MAX_LENGTH))
    return


def _checked_filesystem_mounts(*, filesystems: Any) -> List[Dict[str, str]]:
    """
        Check ``NebiusVmSpec.filesystems``: a list of
        ``{"filesystem_id": ..., "mount_tag": ...}`` entries with distinct
        filesystems and mount tags.

        :param filesystems: The value to check.

        :returns: A new list of ``{"filesystem_id", "mount_tag"}`` dicts.

        :raises: :class:`SemanticError` when an entry is malformed, a mount
            tag is not 1..37 characters, or a filesystem or tag repeats.
    """
    if not isinstance(filesystems, (list, tuple)):
        raise SemanticError(
            "'spec.filesystems' must be a list of {{'filesystem_id', "
            "'mount_tag'}} dicts, got {}.".format(type(filesystems).__name__))

    out: List[Dict[str, str]] = []
    seen_ids = set()
    seen_tags = set()
    for index, entry in enumerate(filesystems):
        if not isinstance(entry, dict):
            raise SemanticError(
                "'spec.filesystems[{}]' must be a dict.".format(index))
        unknown = sorted(set(entry.keys()) - {"filesystem_id", "mount_tag"})
        if len(unknown) > 0:
            raise SemanticError(
                "'spec.filesystems[{}]' has unknown keys: {}.".format(
                    index, ", ".join(str(k) for k in unknown)))
        filesystem_id = entry.get("filesystem_id", None)
        if not isinstance(filesystem_id, str) or len(filesystem_id) == 0:
            raise SemanticError(
                "'spec.filesystems[{}].filesystem_id' must be a non-empty "
                "string.".format(index))
        mount_tag = entry.get("mount_tag", None)
        _check_mount_tag(mount_tag=mount_tag,
                         param_name="spec.filesystems[{}].mount_tag".format(
                             index))
        if filesystem_id in seen_ids or mount_tag in seen_tags:
            raise SemanticError(
                "'spec.filesystems[{}]' repeats a filesystem or mount "
                "tag.".format(index))
        seen_ids.add(filesystem_id)
        seen_tags.add(mount_tag)
        out.append({"filesystem_id": filesystem_id, "mount_tag": mount_tag})
    rtnval = out
    return rtnval


def render_user_data(*, user_data: Optional[str],
                     public_keys: List[str],
                     ssh_user: Optional[str] = None,
                     ssh_user_sudo: bool = False) -> Optional[str]:
    """
        Add SSH public keys to cloud-init user data.

        Without ``ssh_user`` the keys are top-level ``ssh_authorized_keys``,
        which cloud-init gives to the image's default user (for example
        ``ubuntu``): the image must define one.  With ``ssh_user`` they go to
        a ``users:`` entry, the form the Nebius documentation uses
        (docs.nebius.com compute/virtual-machines/manage.md: ``users: - name,
        sudo, shell, ssh_authorized_keys``); that entry gets passwordless sudo
        only with ``ssh_user_sudo=True``.

        :param user_data: The caller's user data, or ``None``.
        :param public_keys: OpenSSH public-key lines.
        :param ssh_user: The user to create for the keys, or ``None`` for the
            image's default user.  ``root`` and ``admin`` are reserved by
            Nebius.
        :param ssh_user_sudo: Give ``ssh_user`` ``ALL=(ALL) NOPASSWD:ALL``.

        :returns: The user data unchanged when there are no keys; a new
            ``#cloud-config`` document when there is no user data; otherwise
            the caller's cloud-config with the keys appended.

        :raises: :class:`SemanticError` when keys must be added to user data
            that is not a ``#cloud-config`` document, or that already sets
            the top-level key being added (``ssh_authorized_keys`` or
            ``users``), or ``ssh_user`` is not a valid user name.
    """
    if len(public_keys) == 0:
        rtnval = user_data
        return rtnval

    if ssh_user is None:
        key_lines = ["ssh_authorized_keys:"]
        for key in public_keys:
            key_lines.append("  - {}".format(json.dumps(key)))
        top_level = _TOP_LEVEL_SSH_KEYS
        top_level_name = "ssh_authorized_keys"
    else:
        if not isinstance(ssh_user, str) or \
                _SSH_USER_NAME.fullmatch(ssh_user) is None or \
                ssh_user in _RESERVED_SSH_USERS:
            raise SemanticError(
                "'ssh_user' must be a lower-case user name other than root "
                "or admin (reserved by Nebius), got {!r}.".format(ssh_user))
        key_lines = ["users:"]
        key_lines.append("  - name: {}".format(json.dumps(ssh_user)))
        key_lines.append("    shell: /bin/bash")
        if ssh_user_sudo is True:
            key_lines.append("    sudo: \"ALL=(ALL) NOPASSWD:ALL\"")
        key_lines.append("    ssh_authorized_keys:")
        for key in public_keys:
            key_lines.append("      - {}".format(json.dumps(key)))
        top_level = _TOP_LEVEL_USERS
        top_level_name = "users"
    key_block = "\n".join(key_lines) + "\n"

    if user_data is None or len(user_data.strip()) == 0:
        rtnval = "#cloud-config\n" + key_block
        return rtnval

    first_line = user_data.lstrip().split("\n", 1)[0].strip()
    if first_line != "#cloud-config":
        raise SemanticError(
            "SSH keys can only be added to '#cloud-config' user data; put "
            "the keys into the user data yourself or pass cloud-config."
        )
    if top_level.search(user_data) is not None:
        raise SemanticError(
            "The cloud-config user data already sets '{}'; list the keys "
            "there instead of passing ssh_key_ids.".format(top_level_name)
        )

    rtnval = user_data.rstrip("\n") + "\n" + key_block
    return rtnval


def _completed_handle(*, client: Any, resource_id: str) -> NebiusTaskHandle:
    """
        Build a handle for an update that had nothing to change.

        :param client: The owning client.
        :param resource_id: The resource the call was about.

        :returns: A :class:`NebiusTaskHandle` that is already ``DONE``.
    """
    completed = NebiusOperationResult(id=resource_id, done=True,
                                      status="DONE", resource_id=resource_id)
    rtnval = NebiusTaskHandle(operation_id=resource_id, client=client,
                              result=completed, resource_id=resource_id)
    return rtnval


class VmsGroup(RestApiGroup):
    """
        :class:`VmsGroup` exposes the Nebius virtual-machine lifecycle
        (``nebius.compute.v1.InstanceService``, ``/compute/v1/instances``).

        ``launch`` can check platform/preset availability before issuing the
        request and returns the typed model alongside a
        :class:`NebiusTaskHandle`.  Security groups are attached to the VM's
        primary network interface at launch (``NebiusVmSpec
        .security_group_ids``) or replaced later with
        :meth:`set_security_groups`; disks and shared filesystems are attached
        with :meth:`attach_disk` / :meth:`attach_filesystem`.  Those changes
        are instance updates: the instance is read, its spec changed and
        written back (``PATCH /compute/v1/instances``, with ``X-ResetMask``
        when a list is emptied).  Power and terminate operations follow the
        API, with idempotent terminate.
    """

    INSTANCES_LEAF = "/compute/v1/instances"
    PLATFORMS_LEAF = "/compute/v1/platforms"

    def list(self, *, project_id: str,
             aspects: Optional[AspectsNebius] = None
             ) -> List[NebiusVm]:
        """
            List every VM of a project
            (``GET /compute/v1/instances?parentId=``).

            :param project_id: The Nebius project identifier.
            :param aspects: Behaviour control for the call; ``None`` uses
                the client's aspects.

            :returns: A list of :class:`NebiusVm` models.

            :raises: :class:`SemanticError` when ``project_id`` is empty.
        """
        if project_id is None or len(project_id) == 0:
            raise SemanticError("'project_id' must be a non-empty string.")

        raw_items = list_resources(client=self.client,
                                   leaf=self.INSTANCES_LEAF,
                                   params={"parentId": project_id},
                                   aspects=aspects, action="list vms")
        out: List[NebiusVm] = []
        for entry in raw_items:
            out.append(NebiusVm.from_resource(entry))
        rtnval = out
        return rtnval

    def get(self, *, vm_id: str,
            aspects: Optional[AspectsNebius] = None) -> NebiusVm:
        """
            Retrieve a single VM by identifier
            (``GET /compute/v1/instances/{id}``).

            :param vm_id: The Nebius VM identifier.
            :param aspects: Behaviour control for the call; ``None`` uses
                the client's aspects.

            :returns: A :class:`NebiusVm` model.

            :raises: :class:`SemanticError` when ``vm_id`` is empty;
                :class:`NebiusApiError` when the VM does not exist.
        """
        if vm_id is None or len(vm_id) == 0:
            raise SemanticError("'vm_id' must be a non-empty string.")

        resource = get_resource(client=self.client,
                                collection_leaf=self.INSTANCES_LEAF,
                                resource_id=vm_id, aspects=aspects,
                                action="get vm")
        if resource is None:
            raise NebiusApiError(
                "Nebius instance {!r} was not found.".format(vm_id),
                status=404)
        rtnval = NebiusVm.from_resource(resource)
        return rtnval

    def find_by_name(self, *, project_id: str, name: str,
                     aspects: Optional[AspectsNebius] = None
                     ) -> Optional[NebiusVm]:
        """
            Find a VM by name within a project
            (``GET /compute/v1/instances/get-by-name``).

            :param project_id: The Nebius project identifier.
            :param name: The VM name to match.
            :param aspects: Behaviour control for the call; ``None`` uses
                the client's aspects.

            :returns: The matching :class:`NebiusVm`, or ``None``.
        """
        resource = get_resource_by_name(client=self.client,
                                        collection_leaf=self.INSTANCES_LEAF,
                                        parent_id=project_id, name=name,
                                        aspects=aspects,
                                        action="find vm by name")
        rtnval: Optional[NebiusVm] = None
        if resource is not None:
            rtnval = NebiusVm.from_resource(resource)
        return rtnval

    def list_platforms(self, *, project_id: str,
                       aspects: Optional[AspectsNebius] = None
                       ) -> Dict[str, List[str]]:
        """
            List the compute platforms of a project and their presets
            (``GET /compute/v1/platforms?parentId=``).

            :param project_id: The Nebius project identifier.
            :param aspects: Behaviour control for the call; ``None`` uses
                the client's aspects.

            :returns: Platform name (``metadata.name``, e.g.
                ``gpu-h100-sxm``) to the names of its presets.

            :raises: :class:`SemanticError` when ``project_id`` is empty.
        """
        if project_id is None or len(project_id) == 0:
            raise SemanticError("'project_id' must be a non-empty string.")

        raw_items = list_resources(client=self.client,
                                   leaf=self.PLATFORMS_LEAF,
                                   params={"parentId": project_id},
                                   aspects=aspects, action="list platforms")
        out: Dict[str, List[str]] = {}
        for entry in raw_items:
            platform_name = section_of(resource=entry,
                                       name="metadata").get("name", None)
            if not isinstance(platform_name, str):
                continue
            presets: List[str] = []
            spec = section_of(resource=entry, name="spec")
            for preset in spec.get("presets", None) or []:
                if isinstance(preset, dict) and \
                        isinstance(preset.get("name", None), str):
                    presets.append(preset["name"])
            out[platform_name] = presets
        rtnval = out
        return rtnval

    def available_platforms(self, *, project_id: Optional[str] = None,
                             region_id: Optional[str] = None,
                             aspects: Optional[AspectsNebius] = None
                             ) -> List[str]:
        """
            List the compute platform names available to a project.

            Nebius lists platforms per project (the project fixes the
            region); ``region_id`` is accepted for compatibility and not
            sent.

            :param project_id: The Nebius project identifier.
            :param region_id: Ignored.
            :param aspects: Behaviour control for the call; ``None`` uses
                the client's aspects.

            :returns: A list of available platform names.

            :raises: :class:`SemanticError` when ``project_id`` is empty.
        """
        platforms = self.list_platforms(project_id=project_id,
                                        aspects=aspects)
        rtnval = list(platforms.keys())
        return rtnval

    def launch(self, *, spec: NebiusVmSpec,
               aspects: Optional[AspectsNebius] = None
               ) -> Tuple[NebiusVm, NebiusTaskHandle]:
        """
            Launch a virtual machine (``POST /compute/v1/instances``).

            When ``spec.region_id`` is set, the requested platform and preset
            are checked against the platforms of the project
            (``spec.parent_id``); an unavailable one raises
            :class:`NebiusAcceleratorNotAvailableError` before the launch
            request is issued.

            The request carries ``spec.resources{platform, preset}``, a boot
            disk managed by the instance (``bootDisk.managedDisk`` named
            ``<name>-boot``, created from ``image_id``), one network interface
            on ``subnet_id`` with an automatically assigned private address,
            the listed security groups and, with ``public_ip=True``, a public
            address; the GPU cluster (``gpuCluster.id``) when
            ``placement_group_id`` is set; and the cloud-init user data with
            the registered SSH keys of ``ssh_key_ids``.  See
            :class:`NebiusVmSpec`.

            :param spec: The :class:`NebiusVmSpec` request payload.
            :param aspects: Behaviour control for the call; ``None`` uses
                the client's aspects.

            :returns: A tuple of the :class:`NebiusVm` record (built from the
                request and the operation's ``resourceId``) and the
                :class:`NebiusTaskHandle` tracking the launch.

            :raises: :class:`NebiusAcceleratorNotAvailableError` when the
                platform or preset is unavailable; :class:`SemanticError` when
                the spec is inconsistent (bad security-group list, unknown
                ``ssh_key_ids``, unknown ``metadata`` keys, user data the keys
                cannot be added to); :class:`NebiusApiError` when a call fails
                or the image gives no boot-disk size.
        """
        security_group_ids: Optional[List[str]] = None
        if spec.security_group_ids is not None:
            security_group_ids = _checked_id_list(
                values=spec.security_group_ids,
                param_name="spec.security_group_ids")

        secondary_disk_ids: List[str] = []
        if spec.secondary_disk_ids is not None:
            secondary_disk_ids = _checked_id_list(
                values=spec.secondary_disk_ids,
                param_name="spec.secondary_disk_ids", kind="disk")
            if len(set(secondary_disk_ids)) != len(secondary_disk_ids):
                raise SemanticError(
                    "'spec.secondary_disk_ids' lists a disk twice.")
        filesystem_mounts: List[Dict[str, str]] = []
        if spec.filesystems is not None:
            filesystem_mounts = _checked_filesystem_mounts(
                filesystems=spec.filesystems)

        user_data = self._user_data_of(spec=spec)
        boot_disk_type = disk_type_of(
            value=spec.boot_disk_type or DEFAULT_BOOT_DISK_TYPE)

        if spec.region_id is not None and len(spec.region_id) > 0:
            self._check_platform(spec=spec, aspects=aspects)

        boot_disk_size = spec.boot_disk_size_bytes
        if boot_disk_size is None:
            image = self.client.images.get(image_id=spec.image_id,
                                           aspects=aspects)
            boot_disk_size = image.min_disk_size_bytes
            if boot_disk_size is None:
                raise NebiusApiError(
                    "Nebius image {!r} gives no minimum disk size; set "
                    "NebiusVmSpec.boot_disk_size_bytes.".format(spec.image_id)
                )

        nic: Dict[str, Any] = {
            "name": spec.network_interface_name
            or DEFAULT_NETWORK_INTERFACE_NAME,
            "subnetId": spec.subnet_id,
            "ipAddress": {},
        }
        if spec.public_ip is True:
            nic["publicIpAddress"] = {}
        if security_group_ids is not None and len(security_group_ids) > 0:
            nic["securityGroups"] = [{"id": sg_id}
                                     for sg_id in security_group_ids]

        instance_spec: Dict[str, Any] = {
            "resources": {"platform": spec.platform, "preset": spec.preset},
            "bootDisk": {
                "attachMode": ATTACH_MODE_READ_WRITE,
                "managedDisk": {
                    "name": "{}-boot".format(spec.name),
                    "spec": {
                        "type": boot_disk_type,
                        "sizeBytes": str(int(boot_disk_size)),
                        "sourceImageId": spec.image_id,
                    },
                },
            },
            "networkInterfaces": [nic],
        }
        if len(secondary_disk_ids) > 0:
            instance_spec["secondaryDisks"] = [
                {"attachMode": ATTACH_MODE_READ_WRITE,
                 "existingDisk": {"id": disk_id}}
                for disk_id in secondary_disk_ids
            ]
        if len(filesystem_mounts) > 0:
            instance_spec["filesystems"] = [
                {"attachMode": ATTACH_MODE_READ_WRITE,
                 "mountTag": mount["mount_tag"],
                 "existingFilesystem": {"id": mount["filesystem_id"]}}
                for mount in filesystem_mounts
            ]
        if spec.placement_group_id is not None and \
                len(spec.placement_group_id) > 0:
            instance_spec["gpuCluster"] = {"id": spec.placement_group_id}
        if user_data is not None:
            instance_spec["cloudInitUserData"] = user_data

        body: Dict[str, Any] = {
            "metadata": new_metadata(parent_id=spec.parent_id,
                                     name=spec.name, labels=spec.labels),
            "spec": instance_spec,
        }

        client = self.client
        handle = start_operation(client=client, method="POST",
                                 leaf=self.INSTANCES_LEAF, json_body=body,
                                 operations_leaf=self.INSTANCES_LEAF
                                 + "/operations",
                                 aspects=aspects, action="launch vm")
        # Normally named in the first answer; otherwise read from the
        # finished operation so the created resource is never orphaned.
        resource_id = created_resource_id(handle=handle, aspects=aspects,
                                          action="launch vm")

        vm = NebiusVm(id=resource_id, name=spec.name,
                      parent_id=spec.parent_id, platform=spec.platform,
                      preset=spec.preset, subnet_id=spec.subnet_id,
                      status="CREATING",
                      placement_group_id=spec.placement_group_id,
                      labels=spec.labels,
                      security_group_ids=security_group_ids or [])
        rtnval = (vm, handle)
        return rtnval

    def set_security_groups(self, *, vm_id: str,
                            security_group_ids: List[str],
                            aspects: Optional[AspectsNebius] = None
                            ) -> NebiusTaskHandle:
        """
            Replace the security groups of an existing VM's primary network
            interface (``spec.networkInterfaces[0].securityGroups``).

            The list replaces the current set.  An empty list removes the
            explicit groups, and the network's default security group applies
            (network_interface.proto: "If an empty list is provided, the
            default security group for the network will be used").

            :param vm_id: The Nebius VM identifier.
            :param security_group_ids: The security-group identifiers to
                attach, in order.
            :param aspects: Behaviour control for the call; ``None`` uses
                the client's aspects.

            :returns: A :class:`NebiusTaskHandle` tracking the update
                (already complete when nothing changed).

            :raises: :class:`SemanticError` when ``vm_id`` is empty or
                ``security_group_ids`` is not a list of non-empty strings;
                :class:`NebiusApiError` when the VM does not exist or has no
                network interface.
        """
        checked_ids = _checked_id_list(
            values=security_group_ids,
            param_name="security_group_ids")

        def _change(instance_spec: Dict[str, Any]
                    ) -> Tuple[bool, Optional[str]]:
            nics = instance_spec.get("networkInterfaces", None)
            if not isinstance(nics, list) or len(nics) == 0 or \
                    not isinstance(nics[0], dict):
                raise NebiusApiError(
                    "Nebius instance {!r} has no network interface.".format(
                        vm_id))
            current = [entry.get("id") for entry in
                       nics[0].get("securityGroups", None) or []
                       if isinstance(entry, dict)]
            if current == checked_ids:
                rtnval = (False, None)
                return rtnval
            if len(checked_ids) == 0:
                nics[0].pop("securityGroups", None)
                rtnval = (True, "spec.network_interfaces.0.security_groups")
                return rtnval
            nics[0]["securityGroups"] = [{"id": sg_id}
                                         for sg_id in checked_ids]
            rtnval = (True, None)
            return rtnval

        rtnval = self._update_instance(vm_id=vm_id, change=_change,
                                       action="set vm security groups",
                                       aspects=aspects)
        return rtnval

    def attach_disk(self, *, vm_id: str, disk_id: str,
                    read_only: bool = False,
                    aspects: Optional[AspectsNebius] = None
                    ) -> NebiusTaskHandle:
        """
            Attach an existing disk to a VM as a secondary disk
            (``spec.secondaryDisks[] += {attachMode, existingDisk{id}}``).

            :param vm_id: The Nebius VM identifier.
            :param disk_id: The Nebius disk identifier.
            :param read_only: Must be ``False``: Nebius supports only
                ``READ_WRITE`` attachments (docs.nebius.com
                compute/storage/use.md: "The only supported value is
                ``READ_WRITE``").
            :param aspects: Behaviour control for the call; ``None`` uses
                the client's aspects.

            :returns: A :class:`NebiusTaskHandle` tracking the update
                (already complete when the disk was attached).

            :raises: :class:`SemanticError` when an identifier is empty or
                ``read_only`` is ``True``.
        """
        if disk_id is None or len(disk_id) == 0:
            raise SemanticError("'disk_id' must be a non-empty string.")
        _reject_read_only(read_only=read_only)

        def _change(instance_spec: Dict[str, Any]
                    ) -> Tuple[bool, Optional[str]]:
            disks = instance_spec.get("secondaryDisks", None) or []
            for entry in disks:
                existing = section_of(resource=entry, name="existingDisk")
                if existing.get("id", None) == disk_id:
                    rtnval = (False, None)
                    return rtnval
            disks.append({
                "attachMode": ATTACH_MODE_READ_WRITE,
                "existingDisk": {"id": disk_id},
            })
            instance_spec["secondaryDisks"] = disks
            rtnval = (True, None)
            return rtnval

        rtnval = self._update_instance(vm_id=vm_id, change=_change,
                                       action="attach disk", aspects=aspects)
        return rtnval

    def detach_disk(self, *, vm_id: str, disk_id: str,
                    stop_if_running: bool = False,
                    aspects: Optional[AspectsNebius] = None
                    ) -> NebiusTaskHandle:
        """
            Detach a secondary disk from a VM.  Removing the last one sends
            ``X-ResetMask: spec.secondary_disks`` (nebius/api README example).

            The VM must be stopped (docs.nebius.com
            compute/storage/detach-volume.md: "Stop the VM to avoid data
            corruption"); see :meth:`_update_instance` for
            ``stop_if_running``.

            :param vm_id: The Nebius VM identifier.
            :param disk_id: The Nebius disk identifier.
            :param stop_if_running: Opt in to stop a running VM, detach and
                start it again.  Off by default: a running VM is an error.
            :param aspects: Behaviour control for the call; ``None`` uses
                the client's aspects.

            :returns: A :class:`NebiusTaskHandle` tracking the update (or,
                with ``stop_if_running`` on a running VM, the restart);
                already complete when the disk was not attached.

            :raises: :class:`SemanticError` when an identifier is empty;
                :class:`NebiusApiError` (code 9, FAILED_PRECONDITION) when
                the VM is not stopped and ``stop_if_running`` is off.
        """
        if disk_id is None or len(disk_id) == 0:
            raise SemanticError("'disk_id' must be a non-empty string.")

        def _change(instance_spec: Dict[str, Any]
                    ) -> Tuple[bool, Optional[str]]:
            disks = instance_spec.get("secondaryDisks", None) or []
            kept = []
            removed_at: Optional[int] = None
            for index, entry in enumerate(disks):
                existing = section_of(resource=entry, name="existingDisk")
                if existing.get("id", None) != disk_id:
                    kept.append(entry)
                elif removed_at is None:
                    removed_at = index
            if removed_at is None:
                rtnval = (False, None)
                return rtnval
            # Lists are updated element by element (nebius/api README,
            # "Lists and Maps") and removing a managed disk entry deletes
            # that disk (instance.proto, secondary_disks): never shift a
            # managed disk to a new position.
            for entry in disks[removed_at + 1:]:
                if isinstance(entry, dict) and "managedDisk" in entry:
                    raise NebiusApiError(
                        "Detaching disk {!r} from instance {!r} would move a "
                        "managed secondary disk in the list, which can "
                        "delete it; detach it in the Nebius console or "
                        "change the managed disk to an existing disk "
                        "first.".format(disk_id, vm_id))
            if len(kept) == 0:
                instance_spec.pop("secondaryDisks", None)
                rtnval = (True, "spec.secondary_disks")
                return rtnval
            instance_spec["secondaryDisks"] = kept
            rtnval = (True, None)
            return rtnval

        rtnval = self._update_instance(vm_id=vm_id, change=_change,
                                       action="detach disk", aspects=aspects,
                                       require_stopped=True,
                                       stop_if_running=stop_if_running)
        return rtnval

    def attach_filesystem(self, *, vm_id: str, filesystem_id: str,
                          mount_tag: str, read_only: bool = False,
                          stop_if_running: bool = False,
                          aspects: Optional[AspectsNebius] = None
                          ) -> NebiusTaskHandle:
        """
            Attach a shared filesystem to a VM
            (``spec.filesystems[] += {attachMode, mountTag,
            existingFilesystem{id}}``).  Inside the guest it is mounted with
            ``mount -t virtiofs <mount_tag> <path>``.

            The VM must be stopped (docs.nebius.com compute/storage/use.md:
            "To attach shared filesystems to an existing VM, stop the VM
            first").  To give a new VM its filesystems without a restart, pass
            them to :meth:`launch` (``NebiusVmSpec.filesystems``).

            :param vm_id: The Nebius VM identifier.
            :param filesystem_id: The Nebius filesystem identifier.
            :param mount_tag: The device name the guest mounts (at most 37
                characters).
            :param read_only: Must be ``False``: Nebius supports only
                ``READ_WRITE`` attachments.
            :param stop_if_running: Opt in to stop a running VM, attach and
                start it again.  Off by default: a running VM is an error.
            :param aspects: Behaviour control for the call; ``None`` uses
                the client's aspects.

            :returns: A :class:`NebiusTaskHandle` tracking the update (or,
                with ``stop_if_running`` on a running VM, the restart);
                already complete when the filesystem was attached.

            :raises: :class:`SemanticError` when an argument is empty, the
                mount tag is too long or ``read_only`` is ``True``;
                :class:`NebiusApiError` (code 9, FAILED_PRECONDITION) when
                the VM is not stopped and ``stop_if_running`` is off.
        """
        if filesystem_id is None or len(filesystem_id) == 0:
            raise SemanticError("'filesystem_id' must be a non-empty string.")
        _check_mount_tag(mount_tag=mount_tag, param_name="mount_tag")
        _reject_read_only(read_only=read_only)

        def _change(instance_spec: Dict[str, Any]
                    ) -> Tuple[bool, Optional[str]]:
            filesystems = instance_spec.get("filesystems", None) or []
            for entry in filesystems:
                existing = section_of(resource=entry,
                                      name="existingFilesystem")
                if existing.get("id", None) == filesystem_id:
                    rtnval = (False, None)
                    return rtnval
            filesystems.append({
                "attachMode": ATTACH_MODE_READ_WRITE,
                "mountTag": mount_tag,
                "existingFilesystem": {"id": filesystem_id},
            })
            instance_spec["filesystems"] = filesystems
            rtnval = (True, None)
            return rtnval

        rtnval = self._update_instance(vm_id=vm_id, change=_change,
                                       action="attach filesystem",
                                       aspects=aspects, require_stopped=True,
                                       stop_if_running=stop_if_running)
        return rtnval

    def detach_filesystem(self, *, vm_id: str, filesystem_id: str,
                          stop_if_running: bool = False,
                          aspects: Optional[AspectsNebius] = None
                          ) -> NebiusTaskHandle:
        """
            Detach a shared filesystem from a VM.  Removing the last one sends
            ``X-ResetMask: spec.filesystems``.  The VM must be stopped
            (docs.nebius.com compute/storage/detach-volume.md).

            :param vm_id: The Nebius VM identifier.
            :param filesystem_id: The Nebius filesystem identifier.
            :param stop_if_running: Opt in to stop a running VM, detach and
                start it again.  Off by default: a running VM is an error.
            :param aspects: Behaviour control for the call; ``None`` uses
                the client's aspects.

            :returns: A :class:`NebiusTaskHandle` tracking the update (or,
                with ``stop_if_running`` on a running VM, the restart);
                already complete when the filesystem was not attached.

            :raises: :class:`SemanticError` when an identifier is empty;
                :class:`NebiusApiError` (code 9, FAILED_PRECONDITION) when
                the VM is not stopped and ``stop_if_running`` is off.
        """
        if filesystem_id is None or len(filesystem_id) == 0:
            raise SemanticError("'filesystem_id' must be a non-empty string.")

        def _change(instance_spec: Dict[str, Any]
                    ) -> Tuple[bool, Optional[str]]:
            filesystems = instance_spec.get("filesystems", None) or []
            kept = []
            for entry in filesystems:
                existing = section_of(resource=entry,
                                      name="existingFilesystem")
                if existing.get("id", None) != filesystem_id:
                    kept.append(entry)
            if len(kept) == len(filesystems):
                rtnval = (False, None)
                return rtnval
            if len(kept) == 0:
                instance_spec.pop("filesystems", None)
                rtnval = (True, "spec.filesystems")
                return rtnval
            instance_spec["filesystems"] = kept
            rtnval = (True, None)
            return rtnval

        rtnval = self._update_instance(vm_id=vm_id, change=_change,
                                       action="detach filesystem",
                                       aspects=aspects, require_stopped=True,
                                       stop_if_running=stop_if_running)
        return rtnval

    def power_on(self, *, vm_id: str,
                 aspects: Optional[AspectsNebius] = None
                 ) -> NebiusTaskHandle:
        """
            Power a VM on (``POST /compute/v1/instances/start``).

            :param vm_id: The Nebius VM identifier.
            :param aspects: Behaviour control for the call; ``None`` uses
                the client's aspects.

            :returns: A :class:`NebiusTaskHandle` tracking the power-on.

            :raises: :class:`SemanticError` when ``vm_id`` is empty.
        """
        rtnval = self._power_action(vm_id=vm_id, action="start",
                                    aspects=aspects)
        return rtnval

    def power_off(self, *, vm_id: str,
                  aspects: Optional[AspectsNebius] = None
                  ) -> NebiusTaskHandle:
        """
            Power a VM off (``POST /compute/v1/instances/stop``).

            :param vm_id: The Nebius VM identifier.
            :param aspects: Behaviour control for the call; ``None`` uses
                the client's aspects.

            :returns: A :class:`NebiusTaskHandle` tracking the power-off.

            :raises: :class:`SemanticError` when ``vm_id`` is empty.
        """
        rtnval = self._power_action(vm_id=vm_id, action="stop",
                                    aspects=aspects)
        return rtnval

    def _power_action(self, *, vm_id: str, action: str,
                      aspects: Optional[AspectsNebius]) -> NebiusTaskHandle:
        """
            Issue a power action against a VM: ``POST
            /compute/v1/instances/<action>`` with body ``{"id": vm_id}``.

            :param vm_id: The Nebius VM identifier.
            :param action: ``start`` or ``stop``.
            :param aspects: Behaviour control for the call; ``None`` uses
                the client's aspects.

            :returns: A :class:`NebiusTaskHandle` tracking the action.

            :raises: :class:`SemanticError` when ``vm_id`` is empty.
        """
        if vm_id is None or len(vm_id) == 0:
            raise SemanticError("'vm_id' must be a non-empty string.")

        rtnval = start_operation(client=self.client, method="POST",
                                 leaf="{}/{}".format(self.INSTANCES_LEAF,
                                                     action),
                                 json_body={"id": vm_id},
                                 operations_leaf=self.INSTANCES_LEAF
                                 + "/operations",
                                 aspects=aspects,
                                 action="power {} vm".format(action))
        return rtnval

    def terminate(self, *, vm_id: str,
                  aspects: Optional[AspectsNebius] = None
                  ) -> Optional[NebiusTaskHandle]:
        """
            Terminate a VM (``DELETE /compute/v1/instances/{id}``).  A 404 is
            treated as already-terminated and yields ``None`` (idempotent
            terminate).  The boot disk, managed by the instance, goes with it.

            :param vm_id: The Nebius VM identifier.
            :param aspects: Behaviour control for the call; ``None`` uses
                the client's aspects.

            :returns: A :class:`NebiusTaskHandle` tracking the terminate,
                or ``None`` when the VM was already absent.

            :raises: :class:`SemanticError` when ``vm_id`` is empty.
        """
        if vm_id is None or len(vm_id) == 0:
            raise SemanticError("'vm_id' must be a non-empty string.")

        client = self.client
        leaf = compose_leaf(parts=self.INSTANCES_LEAF.strip("/").split("/")
                            + [vm_id])
        response = client.request(method="DELETE", leaf=leaf, aspects=aspects)

        if is_not_found(response=response):
            rtnval: Optional[NebiusTaskHandle] = None
            return rtnval

        raise_for_status(response=response, action="terminate vm")
        op_id, resource_id = parse_operation(payload=response.json())
        rtnval = NebiusTaskHandle(operation_id=op_id, client=client,
                                  operations_leaf=self.INSTANCES_LEAF
                                  + "/operations",
                                  resource_id=resource_id or vm_id)
        return rtnval

    def _user_data_of(self, *, spec: NebiusVmSpec) -> Optional[str]:
        """
            Build the cloud-init user data of a launch: the caller's user data
            (``cloud_init_user_data`` or ``metadata["user-data"]``) with the
            registered keys of ``ssh_key_ids`` added.

            :param spec: The launch spec.

            :returns: The user data, or ``None``.

            :raises: :class:`SemanticError` on unknown metadata keys, user data
                given twice, or an unknown ssh key id.
        """
        user_data = spec.cloud_init_user_data
        metadata = spec.metadata or {}
        unknown_keys = [key for key in metadata.keys()
                        if key not in _USER_DATA_KEYS]
        if len(unknown_keys) > 0:
            raise SemanticError(
                "NebiusVmSpec.metadata supports only the cloud-init user data "
                "('user-data'); Nebius instances have no other metadata. "
                "Unknown keys: {}.".format(", ".join(sorted(unknown_keys))))
        for key in _USER_DATA_KEYS:
            if key in metadata:
                if user_data is not None:
                    raise SemanticError(
                        "Cloud-init user data was given twice (metadata and "
                        "cloud_init_user_data).")
                user_data = metadata[key]

        public_keys: List[str] = []
        for key_id in spec.ssh_key_ids or []:
            key = self.client.ssh_keys.get(key_id=key_id)
            if key is None:
                raise SemanticError(
                    "ssh key id {!r} is not registered with this client "
                    "(see ssh_keys.register).".format(key_id))
            public_keys.append(key.public_key)

        rtnval = render_user_data(ssh_user=spec.ssh_user,
                                  ssh_user_sudo=spec.ssh_user_sudo is True,
                                  user_data=user_data,
                                  public_keys=public_keys)
        return rtnval

    def _check_platform(self, *, spec: NebiusVmSpec,
                        aspects: Optional[AspectsNebius]) -> None:
        """
            Check the platform and preset of a launch against the project's
            platforms.

            :param spec: The launch spec.
            :param aspects: Behaviour control for the call.

            :returns: ``None``.

            :raises: :class:`NebiusAcceleratorNotAvailableError` when the
                platform or the preset is not offered.
        """
        platforms = self.list_platforms(project_id=spec.parent_id,
                                        aspects=aspects)
        problem = None
        if spec.platform not in platforms:
            problem = "Requested GPU platform is unavailable in the region."
        elif len(platforms[spec.platform]) > 0 and \
                spec.preset not in platforms[spec.platform]:
            problem = "Requested preset is not offered for the platform."

        if problem is not None:
            err_msg_lines = [problem]
            err_msg_lines.append("PLATFORM: {}".format(spec.platform))
            err_msg_lines.append("PRESET: {}".format(spec.preset))
            err_msg_lines.append("REGION: {}".format(spec.region_id))
            err_msg_lines.append("PROJECT: {}".format(spec.parent_id))
            err_msg_lines.append(
                "AVAILABLE: {}".format(", ".join(sorted(platforms.keys())))
            )
            err_msg = os.linesep.join(err_msg_lines)
            raise NebiusAcceleratorNotAvailableError(err_msg)
        return

    def _update_instance(self, *, vm_id: str, change: SpecChange,
                         action: str,
                         aspects: Optional[AspectsNebius],
                         require_stopped: bool = False,
                         stop_if_running: bool = False
                         ) -> NebiusTaskHandle:
        """
            Read an instance, change its spec and write it back with
            ``PATCH /compute/v1/instances``.

            The body is minimal (:func:`update_body_of`): metadata ``id``,
            ``parentId`` and ``resourceVersion`` plus the changed top-level
            spec fields.  A field left out of an update is not changed
            (nebius/api README, "X-ResetMask"), so ``cloudInitUserData`` is
            never echoed back.

            With ``require_stopped`` the instance must be ``STOPPED``
            (``InstanceStatus.state``).  A VM in another state is an error
            unless ``stop_if_running`` is set and the VM is ``RUNNING``: then
            it is stopped, updated and started again, each step waited for;
            when the update fails the VM is started again (failures of that
            restart are logged) and the update error raised.

            :param vm_id: The Nebius VM identifier.
            :param change: Changes the spec in place; returns whether it
                changed and the reset mask to send.
            :param action: Description of the call, for error messages.
            :param aspects: Behaviour control for the calls.
            :param require_stopped: The change needs a stopped VM.
            :param stop_if_running: Opt in to stop a running VM around the
                change.

            :returns: A :class:`NebiusTaskHandle` for the update (for the
                restart when the VM was stopped here), or a completed one when
                nothing changed.

            :raises: :class:`SemanticError` when ``vm_id`` is empty;
                :class:`NebiusApiError` when the VM does not exist, is not
                stopped (code 9, FAILED_PRECONDITION), or a call fails.
        """
        if vm_id is None or len(vm_id) == 0:
            raise SemanticError("'vm_id' must be a non-empty string.")

        client = self.client
        resource = self._read_instance(vm_id=vm_id, aspects=aspects,
                                       action=action)

        new_spec = copy.deepcopy(section_of(resource=resource, name="spec"))
        new_spec.pop("cloudInitUserData", None)
        changed, reset_mask = change(new_spec)
        if changed is False:
            rtnval = _completed_handle(client=client, resource_id=vm_id)
            return rtnval

        stopped_here = False
        if require_stopped is True:
            state = section_of(resource=resource,
                               name="status").get("state", None)
            if state != INSTANCE_STATE_STOPPED:
                if stop_if_running is not True or \
                        state != INSTANCE_STATE_RUNNING:
                    err_msg_lines = [
                        "The Nebius instance must be stopped for this "
                        "change (docs.nebius.com compute/storage)."
                    ]
                    err_msg_lines.append("ACTION: {}".format(action))
                    err_msg_lines.append("INSTANCE: {}".format(vm_id))
                    err_msg_lines.append("STATE: {}".format(state))
                    err_msg_lines.append(
                        "Stop it first (vms.power_off) or pass "
                        "stop_if_running=True for a RUNNING instance.")
                    err_msg = os.linesep.join(err_msg_lines)
                    raise NebiusApiError(err_msg, code=GRPC_FAILED_PRECONDITION)

                stop_handle = self.power_off(vm_id=vm_id, aspects=aspects)
                wait_for_success(handle=stop_handle, aspects=aspects,
                                 action="stop vm for {}".format(action))
                stopped_here = True
                # Re-read: the resourceVersion sent must be current.
                resource = self._read_instance(vm_id=vm_id, aspects=aspects,
                                               action=action)
                new_spec = copy.deepcopy(section_of(resource=resource,
                                                    name="spec"))
                new_spec.pop("cloudInitUserData", None)
                changed, reset_mask = change(new_spec)

        old_spec = section_of(resource=resource, name="spec")
        spec_changes = {}
        for field_name, value in new_spec.items():
            if old_spec.get(field_name, None) != value:
                spec_changes[field_name] = value
        body = update_body_of(resource=resource, spec_changes=spec_changes)

        headers: Optional[Dict[str, str]] = None
        if reset_mask is not None:
            headers = {RESET_MASK_HEADER: reset_mask}

        if stopped_here is False:
            rtnval = start_operation(client=client, method="PATCH",
                                     leaf=self.INSTANCES_LEAF, json_body=body,
                                     operations_leaf=self.INSTANCES_LEAF
                                     + "/operations",
                                     aspects=aspects, action=action,
                                     headers=headers)
            return rtnval

        try:
            if changed is True:
                update_handle = start_operation(
                    client=client, method="PATCH", leaf=self.INSTANCES_LEAF,
                    json_body=body,
                    operations_leaf=self.INSTANCES_LEAF + "/operations",
                    aspects=aspects, action=action, headers=headers)
                wait_for_success(handle=update_handle, aspects=aspects,
                                 action=action)
        except Exception:
            self._start_quietly(vm_id=vm_id, aspects=aspects, action=action)
            raise

        rtnval = self.power_on(vm_id=vm_id, aspects=aspects)
        return rtnval

    def _read_instance(self, *, vm_id: str, aspects: Optional[AspectsNebius],
                       action: str) -> Dict[str, Any]:
        """
            Read an instance for an update.

            :param vm_id: The Nebius VM identifier.
            :param aspects: Behaviour control for the call.
            :param action: Description of the update, for error messages.

            :returns: The instance resource dict.

            :raises: :class:`NebiusApiError` when the VM does not exist.
        """
        resource = get_resource(client=self.client,
                                collection_leaf=self.INSTANCES_LEAF,
                                resource_id=vm_id, aspects=aspects,
                                action="get vm for {}".format(action))
        if resource is None:
            raise NebiusApiError(
                "Nebius instance {!r} was not found.".format(vm_id),
                status=404)
        rtnval = resource
        return rtnval

    def _start_quietly(self, *, vm_id: str,
                       aspects: Optional[AspectsNebius], action: str) -> None:
        """
            Start a VM this group stopped, after the update in between failed.
            A failure is logged and does not replace the original error.

            :param vm_id: The Nebius VM identifier.
            :param aspects: Behaviour control for the call.
            :param action: Description of the failed update, for the log.

            :returns: ``None``.
        """
        try:
            self.power_on(vm_id=vm_id, aspects=aspects)
        except Exception as xcpt:
            resolved = self.client.resolve_aspects(aspects=aspects)
            logger = resolved.logger
            if logger is None:
                logger = logging.getLogger(__name__)
            logger.warning(
                "Could not start Nebius instance %s again after a failed "
                "%s: %s", vm_id, action, type(xcpt).__name__)
        return
