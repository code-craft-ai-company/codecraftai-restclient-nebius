"""
    .. module:: nebiussecuritygroupspec
        :platform: Darwin, Linux, Unix, Windows
        :synopsis: Hand-authored typed Nebius API request payload :class:`NebiusSecurityGroupSpec`.

    .. moduleauthor:: Myron Walker <myron.walker@gmail.com>
"""

__author__ = "Myron Walker"
__copyright__ = "Copyright 2026, Code Craft AI LLC"
__credits__ = []


from typing import Optional

from ccai.restclient.base.schemaobject import SchemaObject
from ccai.restclient.base.schemafield import Field


class NebiusSecurityGroupSpec(SchemaObject):
    """
        Request payload to create a Nebius security group
        (``nebius.vpc.v1.CreateSecurityGroupRequest``) and its rules.

        ``ingress_rules`` and ``egress_rules`` hold
        :class:`ccai.restclient.nebius.specs.nebiussecurityrulespec.NebiusSecurityRuleSpec`
        instances or flat rule dicts; each becomes a
        ``nebius.vpc.v1.SecurityRule`` resource under the group.
    """

    vpc_id = Field(str, required=True)
    name = Field(str, required=True)
    ingress_rules = Field(Optional[list], required=False, default=None)
    egress_rules = Field(Optional[list], required=False, default=None)
    labels = Field(Optional[dict], required=False, default=None)
