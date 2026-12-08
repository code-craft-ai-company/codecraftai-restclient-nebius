"""
    .. module:: nebiusvpc
        :platform: Darwin, Linux, Unix, Windows
        :synopsis: Hand-authored typed Nebius API model class :class:`NebiusVpc`.

    Hand-authored from the public Nebius AI Cloud API: the protobuf
    definitions at github.com/nebius/api (nebius/vpc/v1/network.proto) and the REST gateway's
    OpenAPI document (https://api.nebius.cloud/openapi.json, schema
    ``nebius.vpc.v1.Network``).  :meth:`NebiusVpc.from_resource` reads the
    ``{metadata, spec, status}`` JSON envelope the REST API returns.

    .. moduleauthor:: Myron Walker <myron.walker@gmail.com>
"""

__author__ = "Myron Walker"
__copyright__ = "Copyright 2026, Code Craft AI LLC"
__credits__ = []


from typing import Any, Dict, List, Optional

from ccai.restclient.base.schemaobject import SchemaObject
from ccai.restclient.base.schemafield import Field

from ccai.restclient.nebius.nebiuswire import (
    id_list_of, section_of
)


class NebiusVpc(SchemaObject):
    """
        Typed model of a Nebius VPC network (``nebius.vpc.v1.Network``).

        A Nebius network has no CIDR of its own: its private addresses come
        from the IP pools in ``spec.ipv4PrivatePools.pools`` (``pool_ids``).
        ``ipv4_cidr_block`` is the first CIDR of those pools when the client
        resolved them (``vpcs.create`` and ``vpcs.get`` do; ``vpcs.list``
        leaves it ``None``); ``ipv4_cidr_blocks`` holds all of them.
    """

    id = Field(str, required=True)
    name = Field(Optional[str], required=False, default=None)
    parent_id = Field(Optional[str], required=False, default=None)
    ipv4_cidr_block = Field(Optional[str], required=False, default=None)
    status = Field(Optional[str], required=False, default=None)
    labels = Field(Optional[dict], required=False, default=None)
    pool_ids = Field(Optional[list], required=False, default=None)
    ipv4_cidr_blocks = Field(Optional[list], required=False, default=None)

    @classmethod
    def from_resource(cls, resource: Dict[str, Any],
                      ipv4_cidr_blocks: Optional[List[str]] = None
                      ) -> "NebiusVpc":
        """
            Build the model from a ``nebius.vpc.v1.Network`` JSON object.

            :param resource: The resource JSON.
            :param ipv4_cidr_blocks: The private CIDRs of the network's pools,
                when resolved.

            :returns: A :class:`NebiusVpc`.
        """
        metadata = section_of(resource=resource, name="metadata")
        spec = section_of(resource=resource, name="spec")
        status = section_of(resource=resource, name="status")

        private_pools = spec.get("ipv4PrivatePools", None)
        pool_entries = None
        if isinstance(private_pools, dict):
            pool_entries = private_pools.get("pools", None)

        first_cidr = None
        if ipv4_cidr_blocks is not None and len(ipv4_cidr_blocks) > 0:
            first_cidr = ipv4_cidr_blocks[0]

        rtnval = cls(id=metadata.get("id"), name=metadata.get("name"),
                     parent_id=metadata.get("parentId", None),
                     ipv4_cidr_block=first_cidr,
                     status=status.get("state", None),
                     labels=metadata.get("labels", None),
                     pool_ids=id_list_of(entries=pool_entries),
                     ipv4_cidr_blocks=ipv4_cidr_blocks)
        return rtnval
