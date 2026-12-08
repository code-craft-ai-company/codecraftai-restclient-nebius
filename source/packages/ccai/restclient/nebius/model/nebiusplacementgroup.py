"""
    .. module:: nebiusplacementgroup
        :platform: Darwin, Linux, Unix, Windows
        :synopsis: Hand-authored typed Nebius API model class :class:`NebiusPlacementGroup`.

    Hand-authored from the public Nebius AI Cloud API: the protobuf
    definitions at github.com/nebius/api (nebius/compute/v1/gpu_cluster.proto) and the REST gateway's
    OpenAPI document (https://api.nebius.cloud/openapi.json, schema
    ``nebius.compute.v1.GpuCluster``).  :meth:`NebiusPlacementGroup.from_resource` reads the
    ``{metadata, spec, status}`` JSON envelope the REST API returns.

    .. moduleauthor:: Myron Walker <myron.walker@gmail.com>
"""

__author__ = "Myron Walker"
__copyright__ = "Copyright 2026, Code Craft AI LLC"
__credits__ = []


from typing import Any, Dict, Optional

from ccai.restclient.base.schemaobject import SchemaObject
from ccai.restclient.base.schemafield import Field

from ccai.restclient.nebius.nebiuswire import (
    section_of
)


class NebiusPlacementGroup(SchemaObject):
    """
        Typed model of a Nebius GPU cluster (``nebius.compute.v1.GpuCluster``),
        the Nebius resource that places GPU instances on one InfiniBand
        fabric.  The package keeps its historical name "placement group".

        ``interconnect`` and ``infiniband_fabric`` are both
        ``spec.infinibandFabric`` (e.g. ``fabric-3``); ``instance_ids`` is
        ``status.instances``.
    """

    id = Field(str, required=True)
    name = Field(Optional[str], required=False, default=None)
    parent_id = Field(Optional[str], required=False, default=None)
    interconnect = Field(Optional[str], required=False, default=None)
    status = Field(Optional[str], required=False, default=None)
    labels = Field(Optional[dict], required=False, default=None)
    infiniband_fabric = Field(Optional[str], required=False, default=None)
    instance_ids = Field(Optional[list], required=False, default=None)

    @classmethod
    def from_resource(cls, resource: Dict[str, Any]
                      ) -> "NebiusPlacementGroup":
        """
            Build the model from a ``nebius.compute.v1.GpuCluster`` JSON
            object.

            :param resource: The resource JSON.

            :returns: A :class:`NebiusPlacementGroup`.
        """
        metadata = section_of(resource=resource, name="metadata")
        spec = section_of(resource=resource, name="spec")
        status = section_of(resource=resource, name="status")

        fabric = spec.get("infinibandFabric", None)
        state = None
        if status.get("reconciling", False) is True:
            state = "RECONCILING"

        instances = status.get("instances", None)
        if not isinstance(instances, list):
            instances = None

        rtnval = cls(id=metadata.get("id"), name=metadata.get("name"),
                     parent_id=metadata.get("parentId", None),
                     interconnect=fabric, status=state,
                     labels=metadata.get("labels", None),
                     infiniband_fabric=fabric, instance_ids=instances)
        return rtnval
