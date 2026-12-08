"""
    .. module:: test_apigroups
        :platform: Darwin, Linux, Unix, Windows
        :synopsis: Tests for Nebius api-group methods — idempotent create,
                   CIDR validation, VM launch, filesystem + mount-target
                   lifecycle, and idempotent delete.

    .. moduleauthor:: Myron Walker <myron.walker@gmail.com>
"""

__author__ = "Myron Walker"
__copyright__ = "Copyright 2026, Code Craft AI LLC"
__credits__ = []


from ccai import testbase


import requests_mock as rm_module

from ccai.restclient.nebius.exceptions.nebiusexceptions import (
    NebiusAcceleratorNotAvailableError, NebiusCidrValidationError
)
from ccai.restclient.nebius.specs.nebiusvpcspec import NebiusVpcSpec
from ccai.restclient.nebius.specs.nebiussubnetspec import NebiusSubnetSpec
from ccai.restclient.nebius.specs.nebiussecuritygroupspec import (
    NebiusSecurityGroupSpec
)
from ccai.restclient.nebius.specs.nebiusdiskspec import NebiusDiskSpec
from ccai.restclient.nebius.specs.nebiusplacementgroupspec import (
    NebiusPlacementGroupSpec
)
from ccai.restclient.nebius.specs.nebiusvmspec import NebiusVmSpec
from ccai.restclient.nebius.specs.nebiusfilesystemspec import (
    NebiusFilesystemSpec
)
from ccai.restclient.nebius.specs.nebiusmounttargetspec import (
    NebiusMountTargetSpec
)

from .testsupport import (
    TEST_BASE, make_client, register_done_operations,
    register_token_exchange
)


def test_list_projects_follows_paging_cursor():
    """
        ``projects.list`` walks every page following the cursor.
    """
    client = make_client()
    with rm_module.Mocker() as mock:
        register_token_exchange(mock=mock)
        mock.get("{}/iam/v1/tenants".format(TEST_BASE),
                 json={"items": [{"metadata": {"id": "tenant-1"}}]})
        responses = [
            {"json": {"items": [{"metadata": {"id": "p1"}}],
                      "nextPageToken": "tok2"}},
            {"json": {"items": [{"metadata": {"id": "p2"}}]}},
        ]
        mock.get("{}/iam/v1/projects".format(TEST_BASE), responses)

        projects = client.projects.list()

    ids = [p.id for p in projects]
    assert ids == ["p1", "p2"]
    return


def test_create_vpc_is_idempotent_by_name():
    """
        ``vpcs.create`` returns an existing VPC of the same name without
        issuing a POST.
    """
    client = make_client()
    spec = NebiusVpcSpec(parent_id="proj-1", name="vpc-a",
                         ipv4_cidr_block="10.0.0.0/16")
    with rm_module.Mocker() as mock:
        register_token_exchange(mock=mock)
        mock.get("{}/vpc/v1/networks/get-by-name".format(TEST_BASE),
                 json={"metadata": {"id": "vpc-existing", "name": "vpc-a"}})
        post_marker = mock.post("{}/vpc/v1/networks".format(TEST_BASE),
                                json={"id": "should-not-be-used"})

        vpc = client.vpcs.create(spec=spec)

        assert post_marker.called is False
    assert vpc.id == "vpc-existing"
    return


def test_create_vpc_posts_when_absent():
    """
        ``vpcs.create`` POSTs when no VPC of the name exists.
    """
    client = make_client()
    spec = NebiusVpcSpec(parent_id="proj-1", name="vpc-new",
                         ipv4_cidr_block="10.1.0.0/16")
    with rm_module.Mocker() as mock:
        register_token_exchange(mock=mock)
        register_done_operations(mock=mock)
        mock.get("{}/vpc/v1/networks/get-by-name".format(TEST_BASE),
                 status_code=404, json={"code": 5, "message": "not found"})
        mock.get("{}/vpc/v1/pools/get-by-name".format(TEST_BASE),
                 status_code=404, json={"code": 5, "message": "not found"})
        mock.post("{}/vpc/v1/pools".format(TEST_BASE),
                  json={"id": "op-pool", "resourceId": "pool-new-id"})
        mock.post("{}/vpc/v1/networks".format(TEST_BASE),
                  json={"id": "op-net", "resourceId": "vpc-new-id"})
        mock.get("{}/vpc/v1/networks/vpc-new-id".format(TEST_BASE),
                 json={"metadata": {"id": "vpc-new-id", "name": "vpc-new"},
                       "spec": {"ipv4PrivatePools": {
                           "pools": [{"id": "pool-new-id"}]}}})

        vpc = client.vpcs.create(spec=spec)

    assert vpc.id == "vpc-new-id"
    return


def test_create_subnet_rejects_uncontained_cidr():
    """
        ``subnets.create`` raises when the subnet CIDR is not contained in
        the VPC CIDR.
    """
    client = make_client()
    spec = NebiusSubnetSpec(vpc_id="vpc-1", name="sub-a",
                            ipv4_cidr_block="192.168.1.0/24",
                            zone_id="zone-a")
    with rm_module.Mocker() as mock:
        register_token_exchange(mock=mock)
        mock.get("{}/vpc/v1/networks/vpc-1".format(TEST_BASE),
                 json={"metadata": {"id": "vpc-1", "parentId": "proj-1"},
                       "spec": {"ipv4PrivatePools": {
                           "pools": [{"id": "pool-1"}]}}})
        mock.get("{}/vpc/v1/pools/pool-1".format(TEST_BASE),
                 json={"metadata": {"id": "pool-1"},
                       "spec": {"cidrs": [{"cidr": "10.0.0.0/16"}]}})

        with testbase.raises(NebiusCidrValidationError):
            client.subnets.create(spec=spec)
    return


def test_create_subnet_accepts_contained_cidr():
    """
        ``subnets.create`` succeeds when the subnet CIDR is contained.
    """
    client = make_client()
    spec = NebiusSubnetSpec(vpc_id="vpc-1", name="sub-a",
                            ipv4_cidr_block="10.0.1.0/24",
                            zone_id="zone-a")
    with rm_module.Mocker() as mock:
        register_token_exchange(mock=mock)
        mock.get("{}/vpc/v1/networks/vpc-1".format(TEST_BASE),
                 json={"metadata": {"id": "vpc-1", "parentId": "proj-1"},
                       "spec": {"ipv4PrivatePools": {
                           "pools": [{"id": "pool-1"}]}}})
        mock.get("{}/vpc/v1/pools/pool-1".format(TEST_BASE),
                 json={"metadata": {"id": "pool-1"},
                       "spec": {"cidrs": [{"cidr": "10.0.0.0/16"}]}})
        register_done_operations(mock=mock)
        mock.get("{}/vpc/v1/subnets/get-by-name".format(TEST_BASE),
                 status_code=404, json={"code": 5, "message": "not found"})
        mock.post("{}/vpc/v1/subnets".format(TEST_BASE),
                  json={"id": "op-sub", "resourceId": "sub-id"})
        mock.get("{}/vpc/v1/subnets/sub-id".format(TEST_BASE),
                 json={"metadata": {"id": "sub-id", "name": "sub-a"},
                       "spec": {"networkId": "vpc-1"}})

        subnet = client.subnets.create(spec=spec)

    assert subnet.id == "sub-id"
    return


def test_create_security_group_idempotent():
    """
        ``security_groups.create`` is idempotent by name within a VPC.
    """
    client = make_client()
    spec = NebiusSecurityGroupSpec(vpc_id="vpc-1", name="sg-a")
    with rm_module.Mocker() as mock:
        register_token_exchange(mock=mock)
        mock.get("{}/vpc/v1/networks/vpc-1".format(TEST_BASE),
                 json={"metadata": {"id": "vpc-1", "parentId": "proj-1"}})
        mock.get("{}/vpc/v1/security-groups/get-by-name".format(TEST_BASE),
                 json={"metadata": {"id": "sg-existing", "name": "sg-a"},
                       "spec": {"networkId": "vpc-1"}})
        mock.get("{}/vpc/v1/security-groups/sg-existing".format(TEST_BASE),
                 json={"metadata": {"id": "sg-existing", "name": "sg-a"},
                       "spec": {"networkId": "vpc-1"}})
        mock.get("{}/vpc/v1/security-rules".format(TEST_BASE), json={})
        post_marker = mock.post("{}/vpc/v1/security-groups".format(TEST_BASE),
                                json={"id": "x"})

        sg = client.security_groups.create(spec=spec)
        assert post_marker.called is False
    assert sg.id == "sg-existing"
    return


def test_register_ssh_key_idempotent():
    """
        ``ssh_keys.register`` returns an existing key of the same name.
        Nebius has no SSH-key resource: the registry is client-side and
        sends nothing.
    """
    client = make_client()
    with rm_module.Mocker() as mock:
        register_token_exchange(mock=mock)
        first = client.ssh_keys.register(name="kp-a",
                                         public_key="ssh-rsa AAA")

        key = client.ssh_keys.register(name="kp-a", public_key="ssh-rsa AAA")
        assert mock.called is False
    assert key.id == first.id
    return


def test_delete_unknown_id_is_no_op():
    """
        A delete against a 404 succeeds as a no-op for every family.
    """
    client = make_client()
    with rm_module.Mocker() as mock:
        register_token_exchange(mock=mock)
        mock.get("{}/vpc/v1/networks/missing".format(TEST_BASE),
                 status_code=404)
        mock.delete("{}/compute/v1/disks/missing".format(TEST_BASE),
                    status_code=404)

        client.vpcs.delete(vpc_id="missing")
        client.disks.delete(disk_id="missing")
        client.ssh_keys.delete(key_id="missing")
    return


def test_create_disk_returns_task_handle():
    """
        ``disks.create`` returns a typed model plus a task handle.
    """
    client = make_client()
    spec = NebiusDiskSpec(parent_id="proj-1", name="disk-a",
                          size_bytes=10_000_000_000, type="ssd")
    with rm_module.Mocker() as mock:
        register_token_exchange(mock=mock)
        mock.post("{}/compute/v1/disks".format(TEST_BASE),
                  json={"id": "op-disk-1", "resourceId": "disk-id"})

        disk, handle = client.disks.create(spec=spec)

    assert disk.id == "disk-id"
    assert handle.operation_id == "op-disk-1"
    return


def test_create_placement_group_with_infiniband():
    """
        ``placement_groups.create`` carries the InfiniBand fabric
        (``GpuClusterSpec.infiniband_fabric``).
    """
    client = make_client()
    spec = NebiusPlacementGroupSpec(parent_id="proj-1", name="pg-a",
                                    interconnect="infiniband",
                                    infiniband_fabric="fabric-2")
    with rm_module.Mocker() as mock:
        register_token_exchange(mock=mock)
        register_done_operations(mock=mock)
        mock.get("{}/compute/v1/gpu-clusters/get-by-name".format(TEST_BASE),
                 status_code=404)
        post = mock.post("{}/compute/v1/gpu-clusters".format(TEST_BASE),
                         json={"id": "op-pg", "resourceId": "pg-id"})
        mock.get("{}/compute/v1/gpu-clusters/pg-id".format(TEST_BASE),
                 json={"metadata": {"id": "pg-id", "name": "pg-a"},
                       "spec": {"infinibandFabric": "fabric-2"}})

        pg = client.placement_groups.create(spec=spec)
        body = post.last_request.json()

    assert pg.id == "pg-id"
    assert body["spec"] == {"infinibandFabric": "fabric-2"}
    assert pg.interconnect == "fabric-2"
    return


def test_launch_vm_returns_model_and_handle():
    """
        ``vms.launch`` POSTs and returns both a record and a task handle.
    """
    client = make_client()
    spec = NebiusVmSpec(parent_id="proj-1", name="vm-a",
                        platform="gpu-h100-sxm", preset="8gpu-128vcpu",
                        subnet_id="sub-1", image_id="img-1")
    with rm_module.Mocker() as mock:
        register_token_exchange(mock=mock)
        mock.get("{}/compute/v1/images/img-1".format(TEST_BASE),
                 json={"metadata": {"id": "img-1"},
                       "status": {"minDiskSizeBytes": "53687091200"}})
        mock.post("{}/compute/v1/instances".format(TEST_BASE),
                  json={"id": "op-vm-1", "resourceId": "vm-id"})

        vm, handle = client.vms.launch(spec=spec)

    assert vm.id == "vm-id"
    assert handle.operation_id == "op-vm-1"
    return


def test_launch_vm_rejects_unavailable_gpu_platform():
    """
        ``vms.launch`` raises before POSTing when the GPU platform is not
        available in the chosen region.
    """
    client = make_client()
    spec = NebiusVmSpec(parent_id="proj-1", name="vm-a",
                        platform="gpu-h200-nvl", preset="8gpu",
                        subnet_id="sub-1", image_id="img-1",
                        region_id="eu-north1")
    with rm_module.Mocker() as mock:
        register_token_exchange(mock=mock)
        mock.get("{}/compute/v1/platforms".format(TEST_BASE),
                 json={"items": [{"metadata": {"name": "gpu-h100-sxm"}}]})
        post_marker = mock.post("{}/compute/v1/instances".format(TEST_BASE),
                                json={"id": "x"})

        with testbase.raises(NebiusAcceleratorNotAvailableError):
            client.vms.launch(spec=spec)
        assert post_marker.called is False
    return


def test_terminate_vm_idempotent_on_404():
    """
        ``vms.terminate`` returns None when the VM is already absent.
    """
    client = make_client()
    with rm_module.Mocker() as mock:
        register_token_exchange(mock=mock)
        mock.delete("{}/compute/v1/instances/gone".format(TEST_BASE),
                    status_code=404)

        handle = client.vms.terminate(vm_id="gone")

    assert handle is None
    return


def test_filesystem_and_mount_target_lifecycle():
    """
        Create a shared filesystem; mount targets do not exist in Nebius
        (a filesystem is attached to an instance), so creating one raises.
    """
    client = make_client()
    fs_spec = NebiusFilesystemSpec(parent_id="proj-1", name="fs-a",
                                   size_bytes=50_000_000_000_000)
    mt_spec = NebiusMountTargetSpec(filesystem_id="fs-id",
                                    subnet_id="sub-1", mount_path="/shared")
    with rm_module.Mocker() as mock:
        register_token_exchange(mock=mock)
        mock.get("{}/compute/v1/filesystems/get-by-name".format(TEST_BASE),
                 status_code=404)
        mock.post("{}/compute/v1/filesystems".format(TEST_BASE),
                  json={"id": "op-fs-1", "resourceId": "fs-id"})

        fs, fs_handle = client.filesystems.create(spec=fs_spec)
        with testbase.raises(NotImplementedError):
            client.mount_targets.create(spec=mt_spec)

    assert fs.id == "fs-id"
    assert fs_handle.operation_id == "op-fs-1"
    return


def test_apply_tags_translates_neutral_shape():
    """
        ``tags.apply`` translates the neutral tag shape into a labels dict
        and updates the resource (``PATCH /vpc/v1/networks``).
    """
    client = make_client()
    with rm_module.Mocker() as mock:
        register_token_exchange(mock=mock)
        register_done_operations(mock=mock)
        mock.get("{}/vpc/v1/networks/vpc-1".format(TEST_BASE),
                 json={"metadata": {"id": "vpc-1", "resourceVersion": "4"},
                       "spec": {}})
        patch_marker = mock.patch("{}/vpc/v1/networks".format(TEST_BASE),
                                  json={"id": "op-tag",
                                        "resourceId": "vpc-1"})

        client.tags.apply(resource_type="vpc", resource_id="vpc-1",
                          tags=[{"env": "ci"}, {"team": "infra"}])

        body = patch_marker.last_request.json()
        assert body["metadata"]["labels"] == {"env": "ci", "team": "infra"}
    return

