"""
    .. module:: nebiussubnet
        :platform: Darwin, Linux, Unix, Windows
        :synopsis: Hand-authored typed Nebius API model class :class:`NebiusSubnet`.

    Hand-authored from the public Nebius AI Cloud API: the protobuf
    definitions at github.com/nebius/api (nebius/vpc/v1/subnet.proto) and the REST gateway's
    OpenAPI document (https://api.nebius.cloud/openapi.json, schema
    ``nebius.vpc.v1.Subnet``).  :meth:`NebiusSubnet.from_resource` reads the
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
    section_of
)


def _subnet_cidrs(*, spec: Dict[str, Any],
                  status: Dict[str, Any]) -> List[str]:
    """
        Collect a subnet's private CIDRs: ``status.ipv4PrivateCidrs`` when
        present, else the CIDRs requested in ``spec.ipv4PrivatePools``.

        :param spec: The subnet ``spec``.
        :param status: The subnet ``status``.

        :returns: The CIDR strings.
    """
    out: List[str] = []
    status_cidrs = status.get("ipv4PrivateCidrs", None)
    if isinstance(status_cidrs, list):
        for cidr in status_cidrs:
            if isinstance(cidr, str):
                out.append(cidr)
    if len(out) > 0:
        return out

    private_pools = spec.get("ipv4PrivatePools", None)
    if isinstance(private_pools, dict):
        for pool in private_pools.get("pools", None) or []:
            if not isinstance(pool, dict):
                continue
            for cidr_entry in pool.get("cidrs", None) or []:
                if isinstance(cidr_entry, dict):
                    cidr = cidr_entry.get("cidr", None)
                    if isinstance(cidr, str):
                        out.append(cidr)
    return out


class NebiusSubnet(SchemaObject):
    """
        Typed model of a Nebius subnet (``nebius.vpc.v1.Subnet``).

        ``vpc_id`` is ``spec.networkId``; ``ipv4_cidr_block`` the first private
        CIDR (all of them in ``ipv4_cidr_blocks``).  Nebius subnets have no
        zone, so ``zone_id`` is always ``None`` in a model read from the API.
    """

    id = Field(str, required=True)
    name = Field(Optional[str], required=False, default=None)
    vpc_id = Field(Optional[str], required=False, default=None)
    ipv4_cidr_block = Field(Optional[str], required=False, default=None)
    zone_id = Field(Optional[str], required=False, default=None)
    status = Field(Optional[str], required=False, default=None)
    labels = Field(Optional[dict], required=False, default=None)
    parent_id = Field(Optional[str], required=False, default=None)
    ipv4_cidr_blocks = Field(Optional[list], required=False, default=None)

    @classmethod
    def from_resource(cls, resource: Dict[str, Any]) -> "NebiusSubnet":
        """
            Build the model from a ``nebius.vpc.v1.Subnet`` JSON object.

            :param resource: The resource JSON.

            :returns: A :class:`NebiusSubnet`.
        """
        metadata = section_of(resource=resource, name="metadata")
        spec = section_of(resource=resource, name="spec")
        status = section_of(resource=resource, name="status")

        cidrs = _subnet_cidrs(spec=spec, status=status)
        first_cidr = cidrs[0] if len(cidrs) > 0 else None

        rtnval = cls(id=metadata.get("id"), name=metadata.get("name"),
                     vpc_id=spec.get("networkId", None),
                     ipv4_cidr_block=first_cidr, zone_id=None,
                     status=status.get("state", None),
                     labels=metadata.get("labels", None),
                     parent_id=metadata.get("parentId", None),
                     ipv4_cidr_blocks=cidrs)
        return rtnval
