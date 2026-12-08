"""
    .. module:: nebiusproject
        :platform: Darwin, Linux, Unix, Windows
        :synopsis: Hand-authored typed Nebius API model class :class:`NebiusProject`.

    Hand-authored from the public Nebius AI Cloud API: the protobuf
    definitions at github.com/nebius/api (nebius/iam/v1/container.proto) and the REST gateway's
    OpenAPI document (https://api.nebius.cloud/openapi.json, schema
    ``nebius.iam.v1.Container``).  :meth:`NebiusProject.from_resource` reads the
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


class NebiusProject(SchemaObject):
    """
        Typed model of a Nebius project (an IAM container; the parent-id
        anchor of every other resource).

        ``region_id`` is the project's region (``spec.region``, else
        ``status.region``); ``status`` is ``status.containerState``;
        ``parent_id`` is the tenant.
    """

    id = Field(str, required=True)
    name = Field(Optional[str], required=False, default=None)
    region_id = Field(Optional[str], required=False, default=None)
    status = Field(Optional[str], required=False, default=None)
    labels = Field(Optional[dict], required=False, default=None)
    parent_id = Field(Optional[str], required=False, default=None)

    @classmethod
    def from_resource(cls, resource: Dict[str, Any]) -> "NebiusProject":
        """
            Build the model from a ``nebius.iam.v1.Container`` JSON object.

            :param resource: The resource JSON.

            :returns: A :class:`NebiusProject`.
        """
        metadata = section_of(resource=resource, name="metadata")
        spec = section_of(resource=resource, name="spec")
        status = section_of(resource=resource, name="status")

        region = spec.get("region", None) or status.get("region", None)

        rtnval = cls(id=metadata.get("id"), name=metadata.get("name"),
                     region_id=region,
                     status=status.get("containerState", None),
                     labels=metadata.get("labels", None),
                     parent_id=metadata.get("parentId", None))
        return rtnval
