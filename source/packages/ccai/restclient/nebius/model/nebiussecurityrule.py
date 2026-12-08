"""
    .. module:: nebiussecurityrule
        :platform: Darwin, Linux, Unix, Windows
        :synopsis: Hand-authored typed Nebius API model class :class:`NebiusSecurityRule`.

    Hand-authored from the public Nebius AI Cloud API: the protobuf
    definitions at github.com/nebius/api (nebius/vpc/v1/security_rule.proto) and the REST gateway's
    OpenAPI document (https://api.nebius.cloud/openapi.json, schema
    ``nebius.vpc.v1.SecurityRule``).  :meth:`NebiusSecurityRule.from_resource` reads the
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


class NebiusSecurityRule(SchemaObject):
    """
        Typed model of a Nebius security rule (``nebius.vpc.v1.SecurityRule``),
        a resource whose parent is a security group.

        ``direction`` is ``INGRESS`` or ``EGRESS`` (which of the
        ``spec.ingress`` / ``spec.egress`` oneof members is set); ``cidrs`` and
        ``peer_security_group_id`` are the source (ingress) or destination
        (egress) match; ``ports`` is ``destinationPorts``.  ``spec`` keeps the
        rule's raw ``spec`` JSON, used to compare rules.
    """

    id = Field(str, required=True)
    name = Field(Optional[str], required=False, default=None)
    security_group_id = Field(Optional[str], required=False, default=None)
    direction = Field(Optional[str], required=False, default=None)
    access = Field(Optional[str], required=False, default=None)
    protocol = Field(Optional[str], required=False, default=None)
    priority = Field(Optional[int], required=False, default=None)
    type = Field(Optional[str], required=False, default=None)
    ports = Field(Optional[list], required=False, default=None)
    cidrs = Field(Optional[list], required=False, default=None)
    peer_security_group_id = Field(Optional[str], required=False,
                                   default=None)
    status = Field(Optional[str], required=False, default=None)
    spec = Field(Optional[dict], required=False, default=None)

    @classmethod
    def from_resource(cls, resource: Dict[str, Any]) -> "NebiusSecurityRule":
        """
            Build the model from a ``nebius.vpc.v1.SecurityRule`` JSON object.

            :param resource: The resource JSON.

            :returns: A :class:`NebiusSecurityRule`.
        """
        metadata = section_of(resource=resource, name="metadata")
        spec = section_of(resource=resource, name="spec")
        status = section_of(resource=resource, name="status")

        direction = None
        cidrs = None
        peer = None
        ports = None
        if isinstance(spec.get("ingress", None), dict):
            direction = "INGRESS"
            match = spec["ingress"]
            cidrs = match.get("sourceCidrs", None)
            peer = match.get("sourceSecurityGroupId", None)
            ports = match.get("destinationPorts", None)
        elif isinstance(spec.get("egress", None), dict):
            direction = "EGRESS"
            match = spec["egress"]
            cidrs = match.get("destinationCidrs", None)
            peer = match.get("destinationSecurityGroupId", None)
            ports = match.get("destinationPorts", None)
        else:
            direction = status.get("direction", None)

        priority = spec.get("priority", None)
        if not isinstance(priority, int) or isinstance(priority, bool):
            priority = None

        rtnval = cls(id=metadata.get("id"), name=metadata.get("name"),
                     security_group_id=metadata.get("parentId", None),
                     direction=direction,
                     access=spec.get("access", None),
                     protocol=spec.get("protocol", None),
                     priority=priority, type=spec.get("type", None),
                     ports=ports, cidrs=cidrs, peer_security_group_id=peer,
                     status=status.get("state", None), spec=spec)
        return rtnval
