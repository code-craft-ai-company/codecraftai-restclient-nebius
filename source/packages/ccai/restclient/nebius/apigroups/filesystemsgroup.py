"""
    .. module:: filesystemsgroup
        :platform: Darwin, Linux, Unix, Windows
        :synopsis: Module that contains the :class:`FilesystemsGroup` api
                   group exposing the Nebius native shared-filesystem
                   endpoints.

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
from ccai.restclient.nebius.model.nebiusfilesystem import NebiusFilesystem
from ccai.restclient.nebius.model.nebiusoperationresult import (
    NebiusOperationResult
)
from ccai.restclient.nebius.model.nebiustaskhandle import NebiusTaskHandle
from ccai.restclient.nebius.nebiuswire import new_metadata
from ccai.restclient.nebius.specs.nebiusfilesystemspec import (
    NebiusFilesystemSpec
)


# nebius.compute.v1.FilesystemSpec.FilesystemType values.
FILESYSTEM_TYPES = frozenset({"NETWORK_SSD", "NETWORK_HDD", "WEKA", "VAST"})

DEFAULT_FILESYSTEM_TYPE = "NETWORK_SSD"


def filesystem_type_of(*, value: Optional[str]) -> str:
    """
        Normalise a filesystem type to a ``FilesystemSpec.FilesystemType``
        name.

        :param value: The type (``network-ssd`` style accepted), or ``None``
            for ``NETWORK_SSD``.

        :returns: The ``FilesystemType`` name.

        :raises: :class:`SemanticError` when the value names no type.
    """
    if value is None:
        rtnval = DEFAULT_FILESYSTEM_TYPE
        return rtnval
    normalised = str(value).strip().upper().replace("-", "_")
    if normalised not in FILESYSTEM_TYPES:
        raise SemanticError(
            "Unknown Nebius filesystem type {!r}; known: {}.".format(
                value, ", ".join(sorted(FILESYSTEM_TYPES))))
    rtnval = normalised
    return rtnval


class FilesystemsGroup(RestApiGroup):
    """
        :class:`FilesystemsGroup` exposes the Nebius shared-filesystem
        lifecycle (``nebius.compute.v1.FilesystemService``,
        ``/compute/v1/filesystems``) — create (idempotent by name, async),
        get, list, and delete (no-op on an unknown id).  A filesystem is used
        by attaching it to an instance (:meth:`VmsGroup.attach_filesystem`).
    """

    FILESYSTEMS_LEAF = "/compute/v1/filesystems"

    def list(self, *, project_id: str,
             aspects: Optional[AspectsNebius] = None
             ) -> List[NebiusFilesystem]:
        """
            List every shared filesystem of a project
            (``GET /compute/v1/filesystems?parentId=``).

            :param project_id: The Nebius project identifier.
            :param aspects: Behaviour control for the call; ``None`` uses
                the client's aspects.

            :returns: A list of :class:`NebiusFilesystem` models.

            :raises: :class:`SemanticError` when ``project_id`` is empty.
        """
        if project_id is None or len(project_id) == 0:
            raise SemanticError("'project_id' must be a non-empty string.")

        raw_items = list_resources(client=self.client,
                                   leaf=self.FILESYSTEMS_LEAF,
                                   params={"parentId": project_id},
                                   aspects=aspects,
                                   action="list filesystems")
        out: List[NebiusFilesystem] = []
        for entry in raw_items:
            out.append(NebiusFilesystem.from_resource(entry))
        rtnval = out
        return rtnval

    def find_by_name(self, *, project_id: str, name: str,
                     aspects: Optional[AspectsNebius] = None
                     ) -> Optional[NebiusFilesystem]:
        """
            Find a shared filesystem by name within a project
            (``GET /compute/v1/filesystems/get-by-name``).

            :param project_id: The Nebius project identifier.
            :param name: The filesystem name to match.
            :param aspects: Behaviour control for the call; ``None`` uses
                the client's aspects.

            :returns: The matching :class:`NebiusFilesystem`, or ``None``.
        """
        resource = get_resource_by_name(client=self.client,
                                        collection_leaf=self.FILESYSTEMS_LEAF,
                                        parent_id=project_id, name=name,
                                        aspects=aspects,
                                        action="find filesystem by name")
        rtnval: Optional[NebiusFilesystem] = None
        if resource is not None:
            rtnval = NebiusFilesystem.from_resource(resource)
        return rtnval

    def get(self, *, filesystem_id: str,
            aspects: Optional[AspectsNebius] = None
            ) -> NebiusFilesystem:
        """
            Retrieve a single shared filesystem by identifier
            (``GET /compute/v1/filesystems/{id}``).

            :param filesystem_id: The Nebius filesystem identifier.
            :param aspects: Behaviour control for the call; ``None`` uses
                the client's aspects.

            :returns: A :class:`NebiusFilesystem` model.

            :raises: :class:`SemanticError` when the identifier is empty;
                :class:`NebiusApiError` when the filesystem does not exist.
        """
        if filesystem_id is None or len(filesystem_id) == 0:
            raise SemanticError(
                "'filesystem_id' must be a non-empty string."
            )

        resource = get_resource(client=self.client,
                                collection_leaf=self.FILESYSTEMS_LEAF,
                                resource_id=filesystem_id, aspects=aspects,
                                action="get filesystem")
        if resource is None:
            raise NebiusApiError(
                "Nebius filesystem {!r} was not found.".format(filesystem_id),
                status=404)
        rtnval = NebiusFilesystem.from_resource(resource)
        return rtnval

    def create(self, *, spec: NebiusFilesystemSpec,
               aspects: Optional[AspectsNebius] = None
               ) -> Tuple[NebiusFilesystem, NebiusTaskHandle]:
        """
            Create a shared filesystem idempotently
            (``POST /compute/v1/filesystems``).

            An existing filesystem of the same name in the same project is
            returned with a task handle that is already complete (there is
            no operation to poll; ``wait`` returns at once).

            :param spec: The :class:`NebiusFilesystemSpec` payload.
            :param aspects: Behaviour control for the call; ``None`` uses
                the client's aspects.

            :returns: A tuple of the :class:`NebiusFilesystem` record and
                a :class:`NebiusTaskHandle`.

            :raises: :class:`SemanticError` when ``spec.type`` names no type;
                :class:`NebiusApiError` when the call fails or the operation
                names no filesystem.
        """
        fs_type = filesystem_type_of(value=spec.type)

        existing = self.find_by_name(project_id=spec.parent_id,
                                     name=spec.name, aspects=aspects)
        client = self.client
        if existing is not None:
            completed = NebiusOperationResult(id=existing.id, done=True,
                                              status="DONE",
                                              resource_id=existing.id)
            handle = NebiusTaskHandle(operation_id=existing.id,
                                      client=client, result=completed)
            rtnval = (existing, handle)
            return rtnval

        body: Dict[str, Any] = {
            "metadata": new_metadata(parent_id=spec.parent_id,
                                     name=spec.name, labels=spec.labels),
            "spec": {"sizeBytes": str(int(spec.size_bytes)),
                     "type": fs_type},
        }
        handle = start_operation(client=client, method="POST",
                                 leaf=self.FILESYSTEMS_LEAF, json_body=body,
                                 operations_leaf=self.FILESYSTEMS_LEAF
                                 + "/operations",
                                 aspects=aspects, action="create filesystem")
        # Normally named in the first answer; otherwise read from the
        # finished operation so the created resource is never orphaned.
        resource_id = created_resource_id(handle=handle, aspects=aspects,
                                          action="create filesystem")

        fs = NebiusFilesystem(id=resource_id, name=spec.name,
                              parent_id=spec.parent_id,
                              size_bytes=int(spec.size_bytes),
                              status="CREATING", labels=spec.labels,
                              type=fs_type)
        rtnval = (fs, handle)
        return rtnval

    def delete(self, *, filesystem_id: str,
               aspects: Optional[AspectsNebius] = None) -> None:
        """
            Delete a shared filesystem and wait for the deletion.  A 404 is
            treated as already-removed.

            :param filesystem_id: The Nebius filesystem identifier.
            :param aspects: Behaviour control for the call; ``None`` uses
                the client's aspects.

            :returns: ``None``.

            :raises: :class:`SemanticError` when the identifier is empty.
        """
        if filesystem_id is None or len(filesystem_id) == 0:
            raise SemanticError(
                "'filesystem_id' must be a non-empty string."
            )

        delete_resource(client=self.client,
                        collection_leaf=self.FILESYSTEMS_LEAF,
                        resource_id=filesystem_id, aspects=aspects,
                        action="delete filesystem")
        return
