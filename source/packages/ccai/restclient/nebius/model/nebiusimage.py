"""
    .. module:: nebiusimage
        :platform: Darwin, Linux, Unix, Windows
        :synopsis: Hand-authored typed Nebius API model class :class:`NebiusImage`.

    Hand-authored from the public Nebius AI Cloud API: the protobuf
    definitions at github.com/nebius/api (nebius/compute/v1/image.proto) and the REST gateway's
    OpenAPI document (https://api.nebius.cloud/openapi.json, schema
    ``nebius.compute.v1.Image``).  :meth:`NebiusImage.from_resource` reads the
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


class NebiusImage(SchemaObject):
    """
        Typed model of a Nebius boot image.

        ``family`` is ``spec.imageFamily``, ``version`` ``spec.version``,
        ``architecture`` ``spec.cpuArchitecture``, ``status``
        ``status.state``; ``min_disk_size_bytes`` is the smallest boot disk
        the image fits on (``status.minDiskSizeBytes``).
    """

    id = Field(str, required=True)
    name = Field(Optional[str], required=False, default=None)
    family = Field(Optional[str], required=False, default=None)
    version = Field(Optional[str], required=False, default=None)
    architecture = Field(Optional[str], required=False, default=None)
    status = Field(Optional[str], required=False, default=None)
    parent_id = Field(Optional[str], required=False, default=None)
    min_disk_size_bytes = Field(Optional[int], required=False, default=None)

    @classmethod
    def from_resource(cls, resource: Dict[str, Any]) -> "NebiusImage":
        """
            Build the model from a ``nebius.compute.v1.Image`` JSON object.

            :param resource: The resource JSON.

            :returns: A :class:`NebiusImage`.
        """
        metadata = section_of(resource=resource, name="metadata")
        spec = section_of(resource=resource, name="spec")
        status = section_of(resource=resource, name="status")

        rtnval = cls(id=metadata.get("id"), name=metadata.get("name"),
                     family=spec.get("imageFamily", None),
                     version=spec.get("version", None),
                     architecture=spec.get("cpuArchitecture", None),
                     status=status.get("state", None),
                     parent_id=metadata.get("parentId", None),
                     min_disk_size_bytes=int64_of(
                         value=status.get("minDiskSizeBytes", None)))
        return rtnval
