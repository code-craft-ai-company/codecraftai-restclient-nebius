"""
    .. module:: nebiussecuritygroup
        :platform: Darwin, Linux, Unix, Windows
        :synopsis: Hand-authored typed Nebius API model class :class:`NebiusSecurityGroup`.

    Hand-authored from the public Nebius AI Cloud API: the protobuf
    definitions at github.com/nebius/api (nebius/vpc/v1/security_group.proto) and the REST gateway's
    OpenAPI document (https://api.nebius.cloud/openapi.json, schema
    ``nebius.vpc.v1.SecurityGroup``).  :meth:`NebiusSecurityGroup.from_resource` reads the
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


class NebiusSecurityGroup(SchemaObject):
    """
        Typed model of a Nebius security group
        (``nebius.vpc.v1.SecurityGroup``).

        ``vpc_id`` is ``spec.networkId``.  Rules are separate
        ``nebius.vpc.v1.SecurityRule`` resources whose parent is the group;
        ``ingress_rules`` / ``egress_rules`` hold
        :class:`NebiusSecurityRule` models when the client read them
        (``create``, ``set_rules``, ``get``), and ``None`` when it did not
        (``list``).
    """

    id = Field(str, required=True)
    name = Field(Optional[str], required=False, default=None)
    vpc_id = Field(Optional[str], required=False, default=None)
    ingress_rules = Field(Optional[list], required=False, default=None)
    egress_rules = Field(Optional[list], required=False, default=None)
    labels = Field(Optional[dict], required=False, default=None)
    parent_id = Field(Optional[str], required=False, default=None)
    status = Field(Optional[str], required=False, default=None)
    is_default = Field(Optional[bool], required=False, default=None)

    @classmethod
    def from_resource(cls, resource: Dict[str, Any],
                      ingress_rules: Optional[list] = None,
                      egress_rules: Optional[list] = None
                      ) -> "NebiusSecurityGroup":
        """
            Build the model from a ``nebius.vpc.v1.SecurityGroup`` JSON object.

            :param resource: The resource JSON.
            :param ingress_rules: The group's ingress rules, when read.
            :param egress_rules: The group's egress rules, when read.

            :returns: A :class:`NebiusSecurityGroup`.
        """
        metadata = section_of(resource=resource, name="metadata")
        spec = section_of(resource=resource, name="spec")
        status = section_of(resource=resource, name="status")

        rtnval = cls(id=metadata.get("id"), name=metadata.get("name"),
                     vpc_id=spec.get("networkId", None),
                     ingress_rules=ingress_rules, egress_rules=egress_rules,
                     labels=metadata.get("labels", None),
                     parent_id=metadata.get("parentId", None),
                     status=status.get("state", None),
                     is_default=status.get("default", None))
        return rtnval
