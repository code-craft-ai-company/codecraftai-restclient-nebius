"""
    .. module:: nebiusvm
        :platform: Darwin, Linux, Unix, Windows
        :synopsis: Hand-authored typed Nebius API model class :class:`NebiusVm`.

    Hand-authored from the public Nebius AI Cloud API: the protobuf
    definitions at github.com/nebius/api (nebius/compute/v1/instance.proto, network_interface.proto) and the REST gateway's
    OpenAPI document (https://api.nebius.cloud/openapi.json, schema
    ``nebius.compute.v1.Instance``).  :meth:`NebiusVm.from_resource` reads the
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
    id_list_of, section_of
)


def _host_address_of(*, value: Any) -> Optional[str]:
    """
        Turn an interface address from ``status`` into a plain host address.
        The status carries prefix notation (``10.0.1.5/32``); a single-host
        prefix (``/32``, ``/128``) is dropped, anything else is kept as is.

        :param value: The ``address`` value.

        :returns: The address, or ``None`` when absent.
    """
    rtnval: Optional[str] = None
    if isinstance(value, str) and len(value) > 0:
        rtnval = value
        address, sep, prefix = value.partition("/")
        if sep == "/" and prefix in ("32", "128"):
            rtnval = address
    return rtnval


class NebiusVm(SchemaObject):
    """
        Typed model of a Nebius virtual machine (``nebius.compute.v1.Instance``).

        ``platform``/``preset`` are ``spec.resources``; ``subnet_id`` and
        ``security_group_ids`` belong to the primary network interface
        (``spec.networkInterfaces[0]``; groups at
        ``networkInterfaces[].securityGroups[].id``); ``private_ip`` and
        ``public_ip`` are that interface's addresses from ``status``;
        ``placement_group_id`` is ``spec.gpuCluster.id``; ``status`` is
        ``status.state``.  ``metadata`` is not read back: the instance's
        cloud-init user data is a sensitive field.
    """

    id = Field(str, required=True)
    name = Field(Optional[str], required=False, default=None)
    parent_id = Field(Optional[str], required=False, default=None)
    platform = Field(Optional[str], required=False, default=None)
    preset = Field(Optional[str], required=False, default=None)
    subnet_id = Field(Optional[str], required=False, default=None)
    status = Field(Optional[str], required=False, default=None)
    placement_group_id = Field(Optional[str], required=False, default=None)
    metadata = Field(Optional[dict], required=False, default=None)
    labels = Field(Optional[dict], required=False, default=None)
    security_group_ids = Field(Optional[list], required=False, default=None)
    private_ip = Field(Optional[str], required=False, default=None)
    public_ip = Field(Optional[str], required=False, default=None)
    secondary_disk_ids = Field(Optional[list], required=False, default=None)
    filesystem_ids = Field(Optional[list], required=False, default=None)

    @classmethod
    def from_resource(cls, resource: Dict[str, Any]) -> "NebiusVm":
        """
            Build the model from a ``nebius.compute.v1.Instance`` JSON object.

            :param resource: The resource JSON.

            :returns: A :class:`NebiusVm`.
        """
        metadata = section_of(resource=resource, name="metadata")
        spec = section_of(resource=resource, name="spec")
        status = section_of(resource=resource, name="status")
        resources = section_of(resource=spec, name="resources")
        gpu_cluster = section_of(resource=spec, name="gpuCluster")

        nic_spec: Dict[str, Any] = {}
        nic_specs = spec.get("networkInterfaces", None)
        if isinstance(nic_specs, list) and len(nic_specs) > 0 and \
                isinstance(nic_specs[0], dict):
            nic_spec = nic_specs[0]

        nic_status: Dict[str, Any] = {}
        nic_statuses = status.get("networkInterfaces", None)
        if isinstance(nic_statuses, list) and len(nic_statuses) > 0 and \
                isinstance(nic_statuses[0], dict):
            nic_status = nic_statuses[0]

        private_ip = _host_address_of(value=section_of(
            resource=nic_status, name="ipAddress").get("address", None))
        public_ip = _host_address_of(value=section_of(
            resource=nic_status, name="publicIpAddress").get("address", None))

        secondary_ids: List[str] = []
        for disk in spec.get("secondaryDisks", None) or []:
            existing = section_of(resource=disk, name="existingDisk")
            if isinstance(existing.get("id", None), str):
                secondary_ids.append(existing["id"])

        filesystem_ids: List[str] = []
        for attached in spec.get("filesystems", None) or []:
            existing = section_of(resource=attached,
                                  name="existingFilesystem")
            if isinstance(existing.get("id", None), str):
                filesystem_ids.append(existing["id"])

        rtnval = cls(id=metadata.get("id"), name=metadata.get("name"),
                     parent_id=metadata.get("parentId", None),
                     platform=resources.get("platform", None),
                     preset=resources.get("preset", None),
                     subnet_id=nic_spec.get("subnetId", None),
                     status=status.get("state", None),
                     placement_group_id=gpu_cluster.get("id", None),
                     metadata=None,
                     labels=metadata.get("labels", None),
                     security_group_ids=id_list_of(
                         entries=nic_spec.get("securityGroups", None)),
                     private_ip=private_ip, public_ip=public_ip,
                     secondary_disk_ids=secondary_ids,
                     filesystem_ids=filesystem_ids)
        return rtnval
