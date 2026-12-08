"""
    .. module:: nebiusvmspec
        :platform: Darwin, Linux, Unix, Windows
        :synopsis: Hand-authored typed Nebius API request payload :class:`NebiusVmSpec`.

    .. moduleauthor:: Myron Walker <myron.walker@gmail.com>
"""

__author__ = "Myron Walker"
__copyright__ = "Copyright 2026, Code Craft AI LLC"
__credits__ = []


from typing import Optional

from ccai.restclient.base.schemaobject import SchemaObject
from ccai.restclient.base.schemafield import Field


class NebiusVmSpec(SchemaObject):
    """
        Request payload to launch a Nebius virtual machine
        (``nebius.compute.v1.CreateInstanceRequest``).

        ``platform``/``preset`` become ``spec.resources``.  The boot disk is a
        managed disk created from ``image_id`` (``spec.bootDisk.managedDisk``
        named ``<name>-boot``) of ``boot_disk_type`` (default
        ``NETWORK_SSD``) and ``boot_disk_size_bytes`` (default: the image's
        ``status.minDiskSizeBytes``).  ``subnet_id``, ``security_group_ids``
        and ``public_ip`` describe the primary network interface
        (``spec.networkInterfaces[0]``, named ``network_interface_name``):
        the listed security groups are attached to that interface
        (``securityGroups[].id``; ``None`` or an empty list leaves the
        network's default group), and ``public_ip=True`` asks for a public
        address (none by default).  ``placement_group_id`` is the GPU cluster
        (``spec.gpuCluster.id``).  ``metadata["user-data"]`` (or
        ``cloud_init_user_data``) is the cloud-init user data; the public keys
        of ``ssh_key_ids`` (keys registered with ``ssh_keys.register``) are
        added to it: as top-level ``ssh_authorized_keys`` for the image's
        default user, or, when ``ssh_user`` is set, under a ``users:`` entry
        for that user (passwordless sudo only with ``ssh_user_sudo=True``).
        ``secondary_disk_ids`` (existing disks) and ``filesystems`` (a list of
        ``{"filesystem_id": ..., "mount_tag": ...}``, mount tag at most 37
        characters) are attached at creation, ``READ_WRITE``
        (``spec.secondaryDisks`` / ``spec.filesystems``), so a new VM needs no
        stop/attach/start.  ``region_id``, when set, turns
        on the platform/preset availability check before launch (Nebius lists
        platforms per project, so the check uses ``parent_id``).
    """

    parent_id = Field(str, required=True)
    name = Field(str, required=True)
    platform = Field(str, required=True)
    preset = Field(str, required=True)
    subnet_id = Field(str, required=True)
    image_id = Field(str, required=True)
    region_id = Field(Optional[str], required=False, default=None)
    ssh_key_ids = Field(Optional[list], required=False, default=None)
    placement_group_id = Field(Optional[str], required=False, default=None)
    metadata = Field(Optional[dict], required=False, default=None)
    labels = Field(Optional[dict], required=False, default=None)
    security_group_ids = Field(Optional[list], required=False, default=None)
    public_ip = Field(Optional[bool], required=False, default=None)
    boot_disk_size_bytes = Field(Optional[int], required=False, default=None)
    boot_disk_type = Field(Optional[str], required=False, default=None)
    cloud_init_user_data = Field(Optional[str], required=False, default=None)
    network_interface_name = Field(Optional[str], required=False,
                                   default=None)
    secondary_disk_ids = Field(Optional[list], required=False, default=None)
    filesystems = Field(Optional[list], required=False, default=None)
    ssh_user = Field(Optional[str], required=False, default=None)
    ssh_user_sudo = Field(Optional[bool], required=False, default=None)
