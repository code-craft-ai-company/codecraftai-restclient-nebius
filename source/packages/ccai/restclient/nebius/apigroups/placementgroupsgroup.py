"""
    .. module:: placementgroupsgroup
        :platform: Darwin, Linux, Unix, Windows
        :synopsis: Module that contains the :class:`PlacementGroupsGroup` api
                   group exposing the Nebius IB-enabled placement-group
                   (GPU cluster) endpoints.

    .. moduleauthor:: Myron Walker <myron.walker@gmail.com>
"""

__author__ = "Myron Walker"
__copyright__ = "Copyright 2026, Code Craft AI LLC"
__credits__ = []


from typing import Any, Dict, List, Optional

from ccai.errors.exceptions import SemanticError

from ccai.restclient.base.restapigroup import RestApiGroup

from ccai.restclient.nebius.aspectsnebius import (
    AspectsNebius
)
from ccai.restclient.nebius.apigroups.groupsupport import (
    delete_resource, get_resource, get_resource_by_name, list_resources,
    start_operation, wait_for_success
)
from ccai.restclient.nebius.exceptions.nebiusexceptions import NebiusApiError
from ccai.restclient.nebius.model.nebiusplacementgroup import (
    NebiusPlacementGroup
)
from ccai.restclient.nebius.nebiuswire import new_metadata
from ccai.restclient.nebius.specs.nebiusplacementgroupspec import (
    NebiusPlacementGroupSpec
)


# Interconnect kinds that name no particular InfiniBand fabric.
_GENERIC_INTERCONNECTS = frozenset({"infiniband", "ib", "rdma"})


def fabric_of(*, spec: NebiusPlacementGroupSpec) -> Optional[str]:
    """
        Decide the ``infinibandFabric`` to send for a placement-group spec.

        :param spec: The spec.

        :returns: ``spec.infiniband_fabric`` when set; else
            ``spec.interconnect`` unless it is a generic kind (``infiniband``,
            ``ib``, ``rdma``); else ``None``.
    """
    rtnval: Optional[str] = None
    if spec.infiniband_fabric is not None and len(spec.infiniband_fabric) > 0:
        rtnval = spec.infiniband_fabric
    elif spec.interconnect is not None and len(spec.interconnect) > 0 and \
            spec.interconnect.strip().lower() not in _GENERIC_INTERCONNECTS:
        rtnval = spec.interconnect
    return rtnval


class PlacementGroupsGroup(RestApiGroup):
    """
        :class:`PlacementGroupsGroup` exposes the Nebius GPU-cluster
        lifecycle (``nebius.compute.v1.GpuClusterService``,
        ``/compute/v1/gpu-clusters``) under this package's historical
        "placement group" name — create (idempotent by name, carrying the
        InfiniBand fabric), list, and delete (no-op on an unknown id).  An
        instance joins a GPU cluster at launch (``NebiusVmSpec
        .placement_group_id`` → ``spec.gpuCluster.id``, immutable).
    """

    CLUSTERS_LEAF = "/compute/v1/gpu-clusters"

    def list(self, *, project_id: str,
             aspects: Optional[AspectsNebius] = None
             ) -> List[NebiusPlacementGroup]:
        """
            List every GPU cluster of a project
            (``GET /compute/v1/gpu-clusters?parentId=``).

            :param project_id: The Nebius project identifier.
            :param aspects: Behaviour control for the call; ``None`` uses
                the client's aspects.

            :returns: A list of :class:`NebiusPlacementGroup` models.

            :raises: :class:`SemanticError` when ``project_id`` is empty.
        """
        if project_id is None or len(project_id) == 0:
            raise SemanticError("'project_id' must be a non-empty string.")

        raw_items = list_resources(client=self.client,
                                   leaf=self.CLUSTERS_LEAF,
                                   params={"parentId": project_id},
                                   aspects=aspects,
                                   action="list placement groups")
        out: List[NebiusPlacementGroup] = []
        for entry in raw_items:
            out.append(NebiusPlacementGroup.from_resource(entry))
        rtnval = out
        return rtnval

    def find_by_name(self, *, project_id: str, name: str,
                     aspects: Optional[AspectsNebius] = None
                     ) -> Optional[NebiusPlacementGroup]:
        """
            Find a GPU cluster by name within a project
            (``GET /compute/v1/gpu-clusters/get-by-name``).

            :param project_id: The Nebius project identifier.
            :param name: The cluster name to match.
            :param aspects: Behaviour control for the call; ``None`` uses
                the client's aspects.

            :returns: The matching :class:`NebiusPlacementGroup`, or
                ``None``.
        """
        resource = get_resource_by_name(client=self.client,
                                        collection_leaf=self.CLUSTERS_LEAF,
                                        parent_id=project_id, name=name,
                                        aspects=aspects,
                                        action="find placement group by name")
        rtnval: Optional[NebiusPlacementGroup] = None
        if resource is not None:
            rtnval = NebiusPlacementGroup.from_resource(resource)
        return rtnval

    def create(self, *, spec: NebiusPlacementGroupSpec,
               aspects: Optional[AspectsNebius] = None
               ) -> NebiusPlacementGroup:
        """
            Create a GPU cluster idempotently and wait for it to be created.

            An existing cluster of the same name in the same project is
            returned unchanged.  The fabric sent is :func:`fabric_of`; with a
            generic interconnect kind and no ``infiniband_fabric`` no fabric is
            sent and the service applies its own choice or rejects the
            request.

            :param spec: The :class:`NebiusPlacementGroupSpec` payload.
            :param aspects: Behaviour control for the call; ``None`` uses
                the client's aspects.

            :returns: The created or pre-existing
                :class:`NebiusPlacementGroup`.

            :raises: :class:`NebiusApiError` when a call or operation fails.
        """
        existing = self.find_by_name(project_id=spec.parent_id,
                                     name=spec.name, aspects=aspects)
        if existing is not None:
            rtnval = existing
            return rtnval

        cluster_spec: Dict[str, Any] = {}
        fabric = fabric_of(spec=spec)
        if fabric is not None:
            cluster_spec["infinibandFabric"] = fabric

        body: Dict[str, Any] = {
            "metadata": new_metadata(parent_id=spec.parent_id,
                                     name=spec.name, labels=spec.labels),
            "spec": cluster_spec,
        }
        handle = start_operation(client=self.client, method="POST",
                                 leaf=self.CLUSTERS_LEAF, json_body=body,
                                 operations_leaf=self.CLUSTERS_LEAF
                                 + "/operations",
                                 aspects=aspects,
                                 action="create placement group")
        wait_for_success(handle=handle, aspects=aspects,
                         action="create placement group")

        resource = None
        if handle.resource_id is not None:
            resource = get_resource(client=self.client,
                                    collection_leaf=self.CLUSTERS_LEAF,
                                    resource_id=handle.resource_id,
                                    aspects=aspects,
                                    action="get created placement group")
        if resource is None:
            raise NebiusApiError(
                "Nebius GPU cluster {!r} was not readable after "
                "creation.".format(spec.name))
        rtnval = NebiusPlacementGroup.from_resource(resource)
        return rtnval

    def delete(self, *, placement_group_id: str,
               aspects: Optional[AspectsNebius] = None) -> None:
        """
            Delete a GPU cluster and wait for the deletion.  A 404 is treated
            as already-removed.

            :param placement_group_id: The Nebius GPU-cluster id.
            :param aspects: Behaviour control for the call; ``None`` uses
                the client's aspects.

            :returns: ``None``.

            :raises: :class:`SemanticError` when the identifier is empty.
        """
        if placement_group_id is None or len(placement_group_id) == 0:
            raise SemanticError(
                "'placement_group_id' must be a non-empty string."
            )

        delete_resource(client=self.client,
                        collection_leaf=self.CLUSTERS_LEAF,
                        resource_id=placement_group_id, aspects=aspects,
                        action="delete placement group")
        return
