"""
    .. module:: disksgroup
        :platform: Darwin, Linux, Unix, Windows
        :synopsis: Module that contains the :class:`DisksGroup` api group
                   exposing the Nebius disk lifecycle endpoints.

    .. moduleauthor:: Myron Walker <myron.walker@gmail.com>
"""

__author__ = "Myron Walker"
__copyright__ = "Copyright 2026, Code Craft AI LLC"
__credits__ = []


from typing import Any, Dict, List, Optional, Tuple

from ccai.errors.exceptions import SemanticError

from ccai.restclient.base.restapigroup import RestApiGroup

from ccai.restclient.nebius.aspectsnebius import (
    AspectsNebius
)
from ccai.restclient.nebius.apigroups.groupsupport import (
    created_resource_id,
    delete_resource, get_resource, get_resource_by_name, list_resources,
    start_operation
)
from ccai.restclient.nebius.exceptions.nebiusexceptions import NebiusApiError
from ccai.restclient.nebius.model.nebiusdisk import NebiusDisk
from ccai.restclient.nebius.model.nebiustaskhandle import NebiusTaskHandle
from ccai.restclient.nebius.nebiuswire import new_metadata, parse_operation
from ccai.restclient.nebius.specs.nebiusdiskspec import NebiusDiskSpec


# nebius.compute.v1.DiskSpec.DiskType values.
DISK_TYPES = frozenset({
    "NETWORK_SSD", "NETWORK_HDD", "NETWORK_SSD_NON_REPLICATED",
    "NETWORK_SSD_IO_M3",
})

# Short spellings accepted for a disk type.
_DISK_TYPE_ALIASES = {
    "SSD": "NETWORK_SSD",
    "HDD": "NETWORK_HDD",
    "NRD": "NETWORK_SSD_NON_REPLICATED",
}


def disk_type_of(*, value: str) -> str:
    """
        Normalise a disk type to a ``DiskSpec.DiskType`` name.

        :param value: ``NETWORK_SSD`` or ``network-ssd`` style names, or the
            aliases ``ssd``, ``hdd``, ``nrd``.

        :returns: The ``DiskType`` name.

        :raises: :class:`SemanticError` when the value names no disk type.
    """
    normalised = str(value).strip().upper().replace("-", "_")
    normalised = _DISK_TYPE_ALIASES.get(normalised, normalised)
    if normalised not in DISK_TYPES:
        raise SemanticError(
            "Unknown Nebius disk type {!r}; known: {}.".format(
                value, ", ".join(sorted(DISK_TYPES))))
    rtnval = normalised
    return rtnval


def _operation_id_of(*, payload: Dict[str, Any]) -> str:
    """
        Extract the operation id from a ``nebius.common.v1.Operation``.

        Kept for importers of earlier releases; see
        :func:`ccai.restclient.nebius.nebiuswire.parse_operation`.

        :param payload: The response JSON payload.

        :returns: The operation identifier string.

        :raises: :class:`NebiusApiError` when no operation id is present.
    """
    op_id, _ = parse_operation(payload=payload)
    rtnval = op_id
    return rtnval


class DisksGroup(RestApiGroup):
    """
        :class:`DisksGroup` exposes the Nebius block-storage disk lifecycle
        (``nebius.compute.v1.DiskService``, ``/compute/v1/disks``).  Create
        returns a :class:`NebiusTaskHandle` alongside the typed model.

        Nebius has no disk attach/detach call: a disk is attached by listing
        it in the instance's ``spec.secondaryDisks``.  :meth:`attach` and
        :meth:`detach` update the instance (see :meth:`VmsGroup.attach_disk`).
        Delete waits for the deletion and is a no-op on an unknown id.
    """

    DISKS_LEAF = "/compute/v1/disks"

    def list(self, *, project_id: str,
             aspects: Optional[AspectsNebius] = None
             ) -> List[NebiusDisk]:
        """
            List every disk of a project (``GET /compute/v1/disks?parentId=``).

            :param project_id: The Nebius project identifier.
            :param aspects: Behaviour control for the call; ``None`` uses
                the client's aspects.

            :returns: A list of :class:`NebiusDisk` models.

            :raises: :class:`SemanticError` when ``project_id`` is empty.
        """
        if project_id is None or len(project_id) == 0:
            raise SemanticError("'project_id' must be a non-empty string.")

        raw_items = list_resources(client=self.client, leaf=self.DISKS_LEAF,
                                   params={"parentId": project_id},
                                   aspects=aspects, action="list disks")
        out: List[NebiusDisk] = []
        for entry in raw_items:
            out.append(NebiusDisk.from_resource(entry))
        rtnval = out
        return rtnval

    def get(self, *, disk_id: str,
            aspects: Optional[AspectsNebius] = None) -> NebiusDisk:
        """
            Read one disk (``GET /compute/v1/disks/{id}``).

            :param disk_id: The Nebius disk identifier.
            :param aspects: Behaviour control for the call; ``None`` uses
                the client's aspects.

            :returns: A :class:`NebiusDisk`.

            :raises: :class:`SemanticError` when ``disk_id`` is empty;
                :class:`NebiusApiError` when the disk does not exist.
        """
        if disk_id is None or len(disk_id) == 0:
            raise SemanticError("'disk_id' must be a non-empty string.")

        resource = get_resource(client=self.client,
                                collection_leaf=self.DISKS_LEAF,
                                resource_id=disk_id, aspects=aspects,
                                action="get disk")
        if resource is None:
            raise NebiusApiError(
                "Nebius disk {!r} was not found.".format(disk_id), status=404)
        rtnval = NebiusDisk.from_resource(resource)
        return rtnval

    def find_by_name(self, *, project_id: str, name: str,
                     aspects: Optional[AspectsNebius] = None
                     ) -> Optional[NebiusDisk]:
        """
            Find a disk by name within a project
            (``GET /compute/v1/disks/get-by-name``).

            :param project_id: The Nebius project identifier.
            :param name: The disk name to match.
            :param aspects: Behaviour control for the call; ``None`` uses
                the client's aspects.

            :returns: The matching :class:`NebiusDisk`, or ``None``.
        """
        resource = get_resource_by_name(client=self.client,
                                        collection_leaf=self.DISKS_LEAF,
                                        parent_id=project_id, name=name,
                                        aspects=aspects,
                                        action="find disk by name")
        rtnval: Optional[NebiusDisk] = None
        if resource is not None:
            rtnval = NebiusDisk.from_resource(resource)
        return rtnval

    def create(self, *, spec: NebiusDiskSpec,
               aspects: Optional[AspectsNebius] = None
               ) -> Tuple[NebiusDisk, NebiusTaskHandle]:
        """
            Create a disk (``POST /compute/v1/disks``).

            :param spec: The :class:`NebiusDiskSpec` request payload.
            :param aspects: Behaviour control for the call; ``None`` uses
                the client's aspects.

            :returns: A tuple of the :class:`NebiusDisk` record (built from
                the request and the operation's ``resourceId``) and the
                :class:`NebiusTaskHandle` tracking creation.

            :raises: :class:`SemanticError` when ``spec.type`` names no disk
                type; :class:`NebiusApiError` when the call fails or the
                operation names no disk.
        """
        disk_type = disk_type_of(value=spec.type)

        body: Dict[str, Any] = {
            "metadata": new_metadata(parent_id=spec.parent_id,
                                     name=spec.name, labels=spec.labels),
            "spec": {"sizeBytes": str(int(spec.size_bytes)),
                     "type": disk_type},
        }
        handle = start_operation(client=self.client, method="POST",
                                 leaf=self.DISKS_LEAF, json_body=body,
                                 operations_leaf=self.DISKS_LEAF
                                 + "/operations",
                                 aspects=aspects, action="create disk")
        # Normally named in the first answer; otherwise read from the
        # finished operation so the created resource is never orphaned.
        resource_id = created_resource_id(handle=handle, aspects=aspects,
                                          action="create disk")

        disk = NebiusDisk(id=resource_id, name=spec.name,
                          parent_id=spec.parent_id,
                          size_bytes=int(spec.size_bytes), type=disk_type,
                          status="CREATING", labels=spec.labels)
        rtnval = (disk, handle)
        return rtnval

    def attach(self, *, disk_id: str, instance_id: str,
               aspects: Optional[AspectsNebius] = None
               ) -> NebiusTaskHandle:
        """
            Attach a disk to an instance (read-write).

            :param disk_id: The Nebius disk identifier.
            :param instance_id: The Nebius VM identifier.
            :param aspects: Behaviour control for the call; ``None`` uses
                the client's aspects.

            :returns: A :class:`NebiusTaskHandle` tracking the instance
                update (already complete when the disk was attached).

            :raises: :class:`SemanticError` when an identifier is empty.
        """
        rtnval = self.client.vms.attach_disk(vm_id=instance_id,
                                             disk_id=disk_id,
                                             aspects=aspects)
        return rtnval

    def detach(self, *, disk_id: str, instance_id: str,
               stop_if_running: bool = False,
               aspects: Optional[AspectsNebius] = None
               ) -> NebiusTaskHandle:
        """
            Detach a disk from an instance.  The instance must be stopped
            (see :meth:`VmsGroup.detach_disk`).

            :param disk_id: The Nebius disk identifier.
            :param instance_id: The Nebius VM identifier.
            :param stop_if_running: Opt in to stop a running instance, detach
                and start it again.
            :param aspects: Behaviour control for the call; ``None`` uses
                the client's aspects.

            :returns: A :class:`NebiusTaskHandle` tracking the instance
                update (already complete when the disk was not attached).

            :raises: :class:`SemanticError` when an identifier is empty;
                :class:`NebiusApiError` when the instance is not stopped and
                ``stop_if_running`` is off.
        """
        rtnval = self.client.vms.detach_disk(vm_id=instance_id,
                                             disk_id=disk_id,
                                             stop_if_running=stop_if_running,
                                             aspects=aspects)
        return rtnval

    def delete(self, *, disk_id: str,
               aspects: Optional[AspectsNebius] = None) -> None:
        """
            Delete a disk and wait for the deletion.  A 404 is treated as
            already-removed.

            :param disk_id: The Nebius disk identifier.
            :param aspects: Behaviour control for the call; ``None`` uses
                the client's aspects.

            :returns: ``None``.

            :raises: :class:`SemanticError` when ``disk_id`` is empty.
        """
        if disk_id is None or len(disk_id) == 0:
            raise SemanticError("'disk_id' must be a non-empty string.")

        delete_resource(client=self.client, collection_leaf=self.DISKS_LEAF,
                        resource_id=disk_id, aspects=aspects,
                        action="delete disk")
        return
