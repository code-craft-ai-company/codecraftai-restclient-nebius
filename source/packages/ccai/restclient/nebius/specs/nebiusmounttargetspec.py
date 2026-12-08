"""
    .. module:: nebiusmounttargetspec
        :platform: Darwin, Linux, Unix, Windows
        :synopsis: Hand-authored typed Nebius API request payload :class:`NebiusMountTargetSpec`.

    .. moduleauthor:: Myron Walker <myron.walker@gmail.com>
"""

__author__ = "Myron Walker"
__copyright__ = "Copyright 2026, Code Craft AI LLC"
__credits__ = []


from typing import Optional

from ccai.restclient.base.schemaobject import SchemaObject
from ccai.restclient.base.schemafield import Field


class NebiusMountTargetSpec(SchemaObject):
    """
        Request payload of the former shared-filesystem mount target.

        The public Nebius API has no mount-target resource: a filesystem is
        attached to an instance (``InstanceSpec.filesystems``) and mounted in
        the guest by its mount tag.  Kept so existing imports keep working;
        see :meth:`VmsGroup.attach_filesystem`.
    """

    filesystem_id = Field(str, required=True)
    subnet_id = Field(str, required=True)
    mount_path = Field(Optional[str], required=False, default=None)
