"""
    .. module:: nebiusplacementgroupspec
        :platform: Darwin, Linux, Unix, Windows
        :synopsis: Hand-authored typed Nebius API request payload :class:`NebiusPlacementGroupSpec`.

    .. moduleauthor:: Myron Walker <myron.walker@gmail.com>
"""

__author__ = "Myron Walker"
__copyright__ = "Copyright 2026, Code Craft AI LLC"
__credits__ = []


from typing import Optional

from ccai.restclient.base.schemaobject import SchemaObject
from ccai.restclient.base.schemafield import Field


class NebiusPlacementGroupSpec(SchemaObject):
    """
        Request payload to create a Nebius GPU cluster
        (``nebius.compute.v1.CreateGpuClusterRequest``), the Nebius resource
        behind this package's "placement group".

        ``infiniband_fabric`` is ``GpuClusterSpec.infinibandFabric``, the
        physical InfiniBand fabric (e.g. ``fabric-3``; see
        https://docs.nebius.com/compute/clusters/gpu#fabrics).  When it is not
        set, ``interconnect`` is sent as the fabric unless it is a generic
        kind (``infiniband``, ``ib``, ``rdma``), in which case no fabric is
        sent.
    """

    parent_id = Field(str, required=True)
    name = Field(str, required=True)
    interconnect = Field(str, required=True)
    labels = Field(Optional[dict], required=False, default=None)
    infiniband_fabric = Field(Optional[str], required=False, default=None)
