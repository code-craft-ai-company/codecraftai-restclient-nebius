"""
    .. module:: nebiusdiskspec
        :platform: Darwin, Linux, Unix, Windows
        :synopsis: Hand-authored typed Nebius API request payload :class:`NebiusDiskSpec`.

    .. moduleauthor:: Myron Walker <myron.walker@gmail.com>
"""

__author__ = "Myron Walker"
__copyright__ = "Copyright 2026, Code Craft AI LLC"
__credits__ = []


from typing import Optional

from ccai.restclient.base.schemaobject import SchemaObject
from ccai.restclient.base.schemafield import Field


class NebiusDiskSpec(SchemaObject):
    """
        Request payload to create a Nebius block-storage disk
        (``nebius.compute.v1.CreateDiskRequest``).  ``type`` is a
        ``DiskSpec.DiskType`` (``NETWORK_SSD``, ``NETWORK_HDD``,
        ``NETWORK_SSD_NON_REPLICATED``, ``NETWORK_SSD_IO_M3``); the
        lower-case/dashed spelling (``network-ssd``) and the short aliases
        ``ssd``/``hdd`` are accepted.
    """

    parent_id = Field(str, required=True)
    name = Field(str, required=True)
    size_bytes = Field(int, required=True)
    type = Field(str, required=True)
    labels = Field(Optional[dict], required=False, default=None)
