"""
    .. module:: nebiusdisk
        :platform: Darwin, Linux, Unix, Windows
        :synopsis: Hand-authored typed Nebius API model class :class:`NebiusDisk`.

    Hand-authored from the public Nebius AI Cloud API: the protobuf
    definitions at github.com/nebius/api (nebius/compute/v1/disk.proto) and the REST gateway's
    OpenAPI document (https://api.nebius.cloud/openapi.json, schema
    ``nebius.compute.v1.Disk``).  :meth:`NebiusDisk.from_resource` reads the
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
    int64_of, section_of
)


class NebiusDisk(SchemaObject):
    """
        Typed model of a Nebius block-storage disk (``nebius.compute.v1.Disk``).

        ``type`` is ``spec.type`` (``NETWORK_SSD``, ``NETWORK_HDD``,
        ``NETWORK_SSD_NON_REPLICATED``, ``NETWORK_SSD_IO_M3``); ``status`` is
        ``status.state``; ``attached_to`` is the instance holding the
        read-write attachment (``status.readWriteAttachment``).
    """

    id = Field(str, required=True)
    name = Field(Optional[str], required=False, default=None)
    parent_id = Field(Optional[str], required=False, default=None)
    size_bytes = Field(Optional[int], required=False, default=None)
    type = Field(Optional[str], required=False, default=None)
    status = Field(Optional[str], required=False, default=None)
    attached_to = Field(Optional[str], required=False, default=None)
    labels = Field(Optional[dict], required=False, default=None)

    @classmethod
    def from_resource(cls, resource: Dict[str, Any]) -> "NebiusDisk":
        """
            Build the model from a ``nebius.compute.v1.Disk`` JSON object.

            :param resource: The resource JSON.

            :returns: A :class:`NebiusDisk`.
        """
        metadata = section_of(resource=resource, name="metadata")
        spec = section_of(resource=resource, name="spec")
        status = section_of(resource=resource, name="status")

        size_bytes = int64_of(value=status.get("sizeBytes", None))
        if size_bytes is None:
            size_bytes = int64_of(value=spec.get("sizeBytes", None))

        attached_to = status.get("readWriteAttachment", None)
        if isinstance(attached_to, str) and len(attached_to) == 0:
            attached_to = None

        rtnval = cls(id=metadata.get("id"), name=metadata.get("name"),
                     parent_id=metadata.get("parentId", None),
                     size_bytes=size_bytes, type=spec.get("type", None),
                     status=status.get("state", None),
                     attached_to=attached_to,
                     labels=metadata.get("labels", None))
        return rtnval
