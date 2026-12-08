"""
    .. module:: test_nebiusapi
        :platform: Darwin, Linux, Unix, Windows
        :synopsis: Tests that pin the client's requests and response parsing
                   to the public Nebius AI Cloud REST API (D80): paths,
                   bodies, operations, paging, security rules as resources,
                   NIC security groups, instance updates and idempotency keys.

    The shapes come from github.com/nebius/api (commit 6d36425987a8) and the
    REST gateway's OpenAPI document (https://api.nebius.cloud/openapi.json).
    Every test runs against ``requests_mock`` fakes.

    .. moduleauthor:: Myron Walker <myron.walker@gmail.com>
"""

__author__ = "Myron Walker"
__copyright__ = "Copyright 2026, Code Craft AI LLC"
__credits__ = []


import re
import urllib.parse

import requests_mock as rm_module

from ccai import testbase

from ccai.errors.exceptions import SemanticError

from ccai.interfaces.itaskhandle import TaskState

from ccai.restclient.nebius.apigroups.groupsupport import raise_for_status
from ccai.restclient.nebius.apigroups.sshkeysgroup import ssh_key_fingerprint
from ccai.restclient.nebius.apigroups.vmsgroup import render_user_data
from ccai.restclient.nebius.exceptions.nebiusexceptions import (
    NebiusAcceleratorNotAvailableError, NebiusApiError,
    NebiusCidrValidationError
)
from ccai.restclient.nebius.model.nebiustaskhandle import NebiusTaskHandle
from ccai.restclient.nebius.nebiuswire import operation_outcome
from ccai.restclient.nebius.specs.nebiusfilesystemspec import (
    NebiusFilesystemSpec
)
from ccai.restclient.nebius.specs.nebiusplacementgroupspec import (
    NebiusPlacementGroupSpec
)
from ccai.restclient.nebius.specs.nebiussecuritygroupspec import (
    NebiusSecurityGroupSpec
)
from ccai.restclient.nebius.specs.nebiussecurityrulespec import (
    NebiusSecurityRuleSpec, rule_spec_of
)
from ccai.restclient.nebius.specs.nebiussubnetspec import NebiusSubnetSpec
from ccai.restclient.nebius.specs.nebiusvmspec import NebiusVmSpec
from ccai.restclient.nebius.specs.nebiusvpcspec import NebiusVpcSpec
from ccai.restclient.nebius.specs.nebiusdiskspec import NebiusDiskSpec

from .testsupport import (
    TEST_BASE, fast_aspects, make_client, make_token_client, register_token_exchange
)


SSH_KEY = ("ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIMxYuKpOq1Q0kDv8Q0pYk0cRk4cH"
           "w1F3s2VdVn5yQ0dE ci@example")

_OPERATION_PATH = re.compile(r"/operations/([^/?]+)")


def url(leaf):
    rtnval = "{}{}".format(TEST_BASE, leaf)
    return rtnval


def operation(op_id, resource_id=None, done=False, code=0, message=""):
    """
        Build a ``nebius.common.v1.Operation`` JSON object.
    """
    payload = {"id": op_id, "description": "test"}
    if resource_id is not None:
        payload["resourceId"] = resource_id
    if done is True:
        payload["status"] = {"code": code, "message": message}
        payload["finishedAt"] = "2026-12-07T00:00:00Z"
    return payload


def register_done_operations(*, mock):
    """
        Answer every ``.../operations/{id}`` GET with a finished, successful
        operation of that id.
    """
    def _answer(request, context):
        op_id = _OPERATION_PATH.search(request.path).group(1)
        rtnval = operation(op_id, done=True)
        return rtnval

    mock.get(re.compile(r".*/operations/[^/]+$"), json=_answer)
    return


def query_of(request):
    rtnval = urllib.parse.parse_qs(urllib.parse.urlsplit(request.url).query)
    return rtnval


def network(net_id="vpcnetwork-1", name="net-a", pools=("vpcpool-1",)):
    rtnval = {
        "metadata": {"id": net_id, "parentId": "project-1", "name": name,
                     "resourceVersion": "3"},
        "spec": {"ipv4PrivatePools": {"pools": [{"id": p} for p in pools]}},
        "status": {"state": "READY"},
    }
    return rtnval


def pool(pool_id="vpcpool-1", name="net-a-pool", cidr="10.0.0.0/16"):
    rtnval = {
        "metadata": {"id": pool_id, "parentId": "project-1", "name": name},
        "spec": {"version": "IPV4", "visibility": "PRIVATE",
                 "cidrs": [{"cidr": cidr}]},
        "status": {"cidrs": [cidr], "state": "AVAILABLE"},
    }
    return rtnval


def instance(*, security_groups=None, secondary=None, state="RUNNING"):
    nic = {"name": "eth0", "subnetId": "vpcsubnet-1", "ipAddress": {}}
    if security_groups is not None:
        nic["securityGroups"] = [{"id": g} for g in security_groups]
    spec = {
        "resources": {"platform": "gpu-h100-sxm", "preset": "8gpu-128vcpu"},
        "networkInterfaces": [nic],
        "bootDisk": {"attachMode": "READ_WRITE",
                     "existingDisk": {"id": "computedisk-boot"}},
        "cloudInitUserData": "#cloud-config\n",
    }
    if secondary is not None:
        spec["secondaryDisks"] = [
            {"attachMode": "READ_WRITE", "existingDisk": {"id": d}}
            for d in secondary
        ]
    rtnval = {
        "metadata": {"id": "computeinstance-1", "parentId": "project-1",
                     "name": "vm-a", "resourceVersion": "7",
                     "createdAt": "2026-12-01T00:00:00Z"},
        "spec": spec,
        "status": {"state": state, "networkInterfaces": [
            {"name": "eth0", "ipAddress": {"address": "10.0.1.5/32"}}]},
    }
    return rtnval


# ----------------------------------------------------------------------
# Paging, errors, idempotency keys, operations
# ----------------------------------------------------------------------

def test_list_uses_camel_case_paging_and_tolerates_omitted_items():
    client = make_client()
    with rm_module.Mocker() as mock:
        register_token_exchange(mock=mock)
        mock.get(url("/vpc/v1/networks"), [
            {"json": {"items": [network()], "nextPageToken": "tok-2"}},
            {"json": {}},
        ])
        vpcs = client.vpcs.list(project_id="project-1")
        first, second = [r for r in mock.request_history if r.method == "GET"]

    assert [v.id for v in vpcs] == ["vpcnetwork-1"]
    assert vpcs[0].pool_ids == ["vpcpool-1"]
    assert query_of(first)["parentId"] == ["project-1"]
    assert query_of(first)["pageSize"] == ["100"]
    assert "pageToken" not in query_of(first)
    assert query_of(second)["pageToken"] == ["tok-2"]
    return


def test_error_body_code_is_kept():
    class _Response:
        status_code = 409
        text = '{"code": 6, "message": "already exists"}'

    with testbase.raises(NebiusApiError) as caught:
        raise_for_status(response=_Response(), action="create")

    assert caught.value.status == 409
    assert caught.value.code == 6
    return


def test_modifying_calls_carry_an_idempotency_key():
    client = make_client()
    with rm_module.Mocker() as mock:
        register_token_exchange(mock=mock)
        mock.post(url("/compute/v1/instances/start"),
                  json=operation("op-1", "computeinstance-1"))
        mock.get(url("/compute/v1/instances/computeinstance-1"),
                 json=instance())
        client.vms.power_on(vm_id="computeinstance-1")
        client.vms.get(vm_id="computeinstance-1")
        post = [r for r in mock.request_history
                if r.url.endswith("/instances/start")][0]
        get = mock.request_history[-1]

    key = post.headers["X-Idempotency-Key"]
    assert re.fullmatch(r"[0-9a-f-]{36}", key) is not None
    assert post.json() == {"id": "computeinstance-1"}
    assert "X-Idempotency-Key" not in get.headers
    return


def test_operation_is_polled_on_its_collection_until_status_is_set():
    client = make_client()
    handle = NebiusTaskHandle(operation_id="op-9", client=client,
                              operations_leaf="/compute/v1/disks/operations")
    with rm_module.Mocker() as mock:
        register_token_exchange(mock=mock)
        mock.get(url("/compute/v1/disks/operations/op-9"), [
            {"json": operation("op-9", "computedisk-1")},
            {"json": operation("op-9", "computedisk-1", done=True)},
        ])
        result = handle.wait(aspects=fast_aspects())

    assert result.state == TaskState.SUCCEEDED
    assert result.payload == {"resource_id": "computedisk-1"}
    assert handle.last_result.status == "DONE"
    return


def test_failed_operation_reports_the_grpc_status():
    client = make_client()
    handle = NebiusTaskHandle(operation_id="op-8", client=client,
                              operations_leaf="/vpc/v1/subnets/operations")
    with rm_module.Mocker() as mock:
        register_token_exchange(mock=mock)
        mock.get(url("/vpc/v1/subnets/operations/op-8"),
                 json=operation("op-8", done=True, code=8,
                                message="quota exceeded"))
        result = handle.wait(aspects=fast_aspects())

    assert result.state == TaskState.FAILED
    assert "RESOURCE_EXHAUSTED" in result.error
    assert "quota exceeded" in result.error
    assert handle.last_result.code == 8
    return


def test_handle_without_operations_path_cannot_poll():
    handle = NebiusTaskHandle(operation_id="op-7", client=make_client())
    with testbase.raises(ValueError):
        handle.poll_once(aspects=fast_aspects())
    return


def test_delete_waits_for_the_operation_and_ignores_404():
    client = make_client()
    with rm_module.Mocker() as mock:
        register_token_exchange(mock=mock)
        register_done_operations(mock=mock)
        mock.delete(url("/compute/v1/disks/computedisk-1"),
                    json=operation("op-d", "computedisk-1"))
        mock.delete(url("/compute/v1/disks/missing"), status_code=404,
                    json={"code": 5, "message": "not found"})
        client.disks.delete(disk_id="computedisk-1")
        client.disks.delete(disk_id="missing")
        polled = [r.path for r in mock.request_history
                  if "/operations/" in r.path]

    assert polled == ["/compute/v1/disks/operations/op-d"]
    return


def test_auth_bearer_is_sent_on_real_paths():
    client = make_token_client()
    with rm_module.Mocker() as mock:
        register_token_exchange(mock=mock)
        mock.get(url("/iam/v1/tenants"), json={"items": [
            {"metadata": {"id": "tenant-1", "name": "t"}}]})
        mock.get(url("/iam/v1/projects"), json={"items": [
            {"metadata": {"id": "project-1", "name": "p",
                          "parentId": "tenant-1"},
             "spec": {"region": "eu-north1"},
             "status": {"containerState": "ACTIVE"}},
            {"metadata": {"id": "project-2", "name": "q"},
             "status": {"region": "eu-north1"}},
        ]})
        projects = client.projects.list()
        regions = client.regions.list()
        project_call = [r for r in mock.request_history
                        if r.path == "/iam/v1/projects"][0]

    assert project_call.headers["Authorization"] == \
        "Bearer svc-account-jwt-assertion"
    assert query_of(project_call)["parentId"] == ["tenant-1"]
    assert [p.id for p in projects] == ["project-1", "project-2"]
    assert projects[0].region_id == "eu-north1"
    assert projects[0].status == "ACTIVE"
    assert [r.id for r in regions] == ["eu-north1"]
    return


# ----------------------------------------------------------------------
# Networks, pools, subnets
# ----------------------------------------------------------------------

def test_vpc_create_makes_a_pool_then_the_network():
    client = make_client()
    spec = NebiusVpcSpec(parent_id="project-1", name="net-a",
                         ipv4_cidr_block="10.0.0.0/16",
                         labels={"run": "r1"})
    with rm_module.Mocker() as mock:
        register_token_exchange(mock=mock)
        register_done_operations(mock=mock)
        mock.get(url("/vpc/v1/networks/get-by-name"), status_code=404,
                 json={"code": 5, "message": "not found"})
        mock.get(url("/vpc/v1/pools/get-by-name"), status_code=404,
                 json={"code": 5, "message": "not found"})
        pool_post = mock.post(url("/vpc/v1/pools"),
                              json=operation("op-p", "vpcpool-1"))
        net_post = mock.post(url("/vpc/v1/networks"),
                             json=operation("op-n", "vpcnetwork-1"))
        mock.get(url("/vpc/v1/networks/vpcnetwork-1"), json=network())

        vpc = client.vpcs.create(spec=spec)
        pool_body = pool_post.last_request.json()
        net_body = net_post.last_request.json()

    assert pool_body == {
        "metadata": {"parentId": "project-1", "name": "net-a-pool",
                     "labels": {"run": "r1"}},
        "spec": {"version": "IPV4", "visibility": "PRIVATE",
                 "cidrs": [{"cidr": "10.0.0.0/16"}]},
    }
    assert net_body == {
        "metadata": {"parentId": "project-1", "name": "net-a",
                     "labels": {"run": "r1"}},
        "spec": {"ipv4PrivatePools": {"pools": [{"id": "vpcpool-1"}]}},
    }
    assert vpc.id == "vpcnetwork-1"
    assert vpc.ipv4_cidr_block == "10.0.0.0/16"
    return


def test_vpc_create_deletes_its_pool_when_the_network_fails():
    client = make_client()
    spec = NebiusVpcSpec(parent_id="project-1", name="net-a",
                         ipv4_cidr_block="10.0.0.0/16")
    with rm_module.Mocker() as mock:
        register_token_exchange(mock=mock)
        mock.get(url("/vpc/v1/networks/get-by-name"), status_code=404)
        mock.get(url("/vpc/v1/pools/get-by-name"), status_code=404)
        mock.post(url("/vpc/v1/pools"), json=operation("op-p", "vpcpool-1"))
        mock.get(url("/vpc/v1/pools/operations/op-p"),
                 json=operation("op-p", "vpcpool-1", done=True))
        mock.post(url("/vpc/v1/networks"),
                  json=operation("op-n", "vpcnetwork-1"))
        mock.get(url("/vpc/v1/networks/operations/op-n"),
                 json=operation("op-n", done=True, code=9,
                                message="pool not ready"))
        pool_delete = mock.delete(url("/vpc/v1/pools/vpcpool-1"),
                                  json=operation("op-x", "vpcpool-1"))
        mock.get(url("/vpc/v1/pools/operations/op-x"),
                 json=operation("op-x", done=True))

        with testbase.raises(NebiusApiError):
            client.vpcs.create(spec=spec)
        deleted = pool_delete.called

    assert deleted is True
    return


def test_vpc_create_is_idempotent_by_name():
    client = make_client()
    spec = NebiusVpcSpec(parent_id="project-1", name="net-a",
                         ipv4_cidr_block="10.0.0.0/16")
    with rm_module.Mocker() as mock:
        register_token_exchange(mock=mock)
        mock.get(url("/vpc/v1/networks/get-by-name"), json=network())
        mock.get(url("/vpc/v1/pools/vpcpool-1"), json=pool())
        posts = mock.post(re.compile(re.escape(TEST_BASE) + r"/.*"),
                          json={})

        vpc = client.vpcs.create(spec=spec)
        posted = posts.called

    assert posted is False
    assert vpc.id == "vpcnetwork-1"
    assert vpc.ipv4_cidr_blocks == ["10.0.0.0/16"]
    return


def test_vpc_delete_removes_the_network_then_its_pool():
    client = make_client()
    with rm_module.Mocker() as mock:
        register_token_exchange(mock=mock)
        register_done_operations(mock=mock)
        mock.get(url("/vpc/v1/networks/vpcnetwork-1"), json=network())
        mock.delete(url("/vpc/v1/networks/vpcnetwork-1"),
                    json=operation("op-n", "vpcnetwork-1"))
        mock.get(url("/vpc/v1/pools/vpcpool-1"), json=pool())
        mock.delete(url("/vpc/v1/pools/vpcpool-1"),
                    json=operation("op-p", "vpcpool-1"))
        client.vpcs.delete(vpc_id="vpcnetwork-1")
        deletes = [r.path for r in mock.request_history
                   if r.method == "DELETE"]

    assert deletes == ["/vpc/v1/networks/vpcnetwork-1",
                       "/vpc/v1/pools/vpcpool-1"]
    return


def test_subnet_create_sends_the_cidr_as_a_subnet_pool():
    client = make_client()
    spec = NebiusSubnetSpec(vpc_id="vpcnetwork-1", name="sub-a",
                            ipv4_cidr_block="10.0.1.0/24", zone_id="ignored")
    with rm_module.Mocker() as mock:
        register_token_exchange(mock=mock)
        register_done_operations(mock=mock)
        mock.get(url("/vpc/v1/networks/vpcnetwork-1"), json=network())
        mock.get(url("/vpc/v1/pools/vpcpool-1"), json=pool())
        mock.get(url("/vpc/v1/subnets/get-by-name"), status_code=404,
                 json={"code": 5, "message": "not found"})
        post = mock.post(url("/vpc/v1/subnets"),
                         json=operation("op-s", "vpcsubnet-1"))
        mock.get(url("/vpc/v1/subnets/vpcsubnet-1"), json={
            "metadata": {"id": "vpcsubnet-1", "name": "sub-a",
                         "parentId": "project-1"},
            "spec": {"networkId": "vpcnetwork-1"},
            "status": {"ipv4PrivateCidrs": ["10.0.1.0/24"],
                       "state": "READY"}})

        subnet = client.subnets.create(spec=spec)
        body = post.last_request.json()

    assert body == {
        "metadata": {"parentId": "project-1", "name": "sub-a"},
        "spec": {"networkId": "vpcnetwork-1",
                 "ipv4PrivatePools": {
                     "useNetworkPools": False,
                     "pools": [{"cidrs": [{"cidr": "10.0.1.0/24"}]}]}},
    }
    assert subnet.id == "vpcsubnet-1"
    assert subnet.vpc_id == "vpcnetwork-1"
    assert subnet.ipv4_cidr_block == "10.0.1.0/24"
    assert subnet.zone_id is None
    return


def test_subnet_create_rejects_a_cidr_outside_the_network_pools():
    client = make_client()
    spec = NebiusSubnetSpec(vpc_id="vpcnetwork-1", name="sub-a",
                            ipv4_cidr_block="192.168.1.0/24", zone_id="z")
    with rm_module.Mocker() as mock:
        register_token_exchange(mock=mock)
        mock.get(url("/vpc/v1/networks/vpcnetwork-1"), json=network())
        mock.get(url("/vpc/v1/pools/vpcpool-1"), json=pool())
        post = mock.post(url("/vpc/v1/subnets"), json={})

        with testbase.raises(NebiusCidrValidationError):
            client.subnets.create(spec=spec)
        posted = post.called

    assert posted is False
    return


# ----------------------------------------------------------------------
# Security groups and rules
# ----------------------------------------------------------------------

def _rule(rule_id, direction, spec_match, access="ALLOW", protocol="TCP"):
    spec = {"access": access, "protocol": protocol, "priority": 500,
            "type": "STATEFUL", direction: spec_match}
    rtnval = {"metadata": {"id": rule_id, "parentId": "vpcsecuritygroup-1",
                           "name": rule_id},
              "spec": spec, "status": {"state": "READY"}}
    return rtnval


def _group():
    rtnval = {"metadata": {"id": "vpcsecuritygroup-1", "name": "sg-a",
                           "parentId": "project-1"},
              "spec": {"networkId": "vpcnetwork-1"},
              "status": {"state": "READY"}}
    return rtnval


def test_security_group_create_makes_rules_as_resources():
    client = make_client()
    spec = NebiusSecurityGroupSpec(
        vpc_id="vpcnetwork-1", name="sg-a",
        ingress_rules=[{"access": "ALLOW", "protocol": "tcp",
                        "from_port": 22, "to_port": 22,
                        "source_cidrs": ["0.0.0.0/0"],
                        "description": "ssh"}],
        egress_rules=[NebiusSecurityRuleSpec(protocol="ANY",
                                             destination_cidrs=["0.0.0.0/0"],
                                             type="STATELESS")])
    with rm_module.Mocker() as mock:
        register_token_exchange(mock=mock)
        register_done_operations(mock=mock)
        mock.get(url("/vpc/v1/security-groups/get-by-name"),
                 status_code=404, json={"code": 5, "message": "not found"})
        mock.get(url("/vpc/v1/networks/vpcnetwork-1"), json=network())
        group_post = mock.post(url("/vpc/v1/security-groups"),
                               json=operation("op-g", "vpcsecuritygroup-1"))
        rule_post = mock.post(url("/vpc/v1/security-rules"), [
            {"json": operation("op-r1", "vpcsecurityrule-1")},
            {"json": operation("op-r2", "vpcsecurityrule-2")},
        ])
        mock.get(url("/vpc/v1/security-groups/vpcsecuritygroup-1"),
                 json=_group())
        mock.get(url("/vpc/v1/security-rules"), json={"items": [
            _rule("vpcsecurityrule-1", "ingress",
                  {"sourceCidrs": ["0.0.0.0/0"], "destinationPorts": [22]}),
        ]})

        sg = client.security_groups.create(spec=spec)
        group_body = group_post.last_request.json()
        rule_bodies = [r.json() for r in rule_post.request_history]

    assert group_body == {
        "metadata": {"parentId": "project-1", "name": "sg-a"},
        "spec": {"networkId": "vpcnetwork-1"},
    }
    assert rule_bodies[0]["metadata"]["parentId"] == "vpcsecuritygroup-1"
    assert rule_bodies[0]["metadata"]["name"].startswith("ingress-")
    assert rule_bodies[0]["spec"] == {
        "access": "ALLOW", "protocol": "TCP",
        "ingress": {"sourceCidrs": ["0.0.0.0/0"], "destinationPorts": [22]},
    }
    assert rule_bodies[1]["spec"] == {
        "access": "ALLOW", "protocol": "ANY", "type": "STATELESS",
        "egress": {"destinationCidrs": ["0.0.0.0/0"]},
    }
    assert sg.id == "vpcsecuritygroup-1"
    assert sg.vpc_id == "vpcnetwork-1"
    assert [r.ports for r in sg.ingress_rules] == [[22]]
    return


def test_set_rules_keeps_matches_creates_missing_then_deletes_extras():
    client = make_client()
    existing = [
        _rule("vpcsecurityrule-keep", "ingress",
              {"sourceCidrs": ["0.0.0.0/0"], "destinationPorts": [22]}),
        _rule("vpcsecurityrule-extra", "egress",
              {"destinationCidrs": ["0.0.0.0/0"]}, protocol="ANY"),
    ]
    with rm_module.Mocker() as mock:
        register_token_exchange(mock=mock)
        register_done_operations(mock=mock)
        mock.get(url("/vpc/v1/security-rules"), json={"items": existing})
        mock.post(url("/vpc/v1/security-rules"),
                  json=operation("op-r", "vpcsecurityrule-new"))
        mock.delete(url("/vpc/v1/security-rules/vpcsecurityrule-extra"),
                    json=operation("op-d", "vpcsecurityrule-extra"))
        mock.get(url("/vpc/v1/security-groups/vpcsecuritygroup-1"),
                 json=_group())

        client.security_groups.set_rules(
            sg_id="vpcsecuritygroup-1",
            ingress=[
                {"protocol": "TCP", "from_port": 22, "to_port": 22,
                 "source_cidrs": ["0.0.0.0/0"]},
                {"protocol": "TCP", "from_port": 443, "to_port": 443,
                 "source_cidrs": ["0.0.0.0/0"]},
            ])
        changes = [(r.method, r.path) for r in mock.request_history
                   if r.method in ("POST", "DELETE")
                   and "security-rules" in r.path]
        created = [r.json() for r in mock.request_history
                   if r.method == "POST" and "security-rules" in r.path]

    assert changes == [
        ("POST", "/vpc/v1/security-rules"),
        ("DELETE", "/vpc/v1/security-rules/vpcsecurityrule-extra"),
    ]
    assert created[0]["spec"]["ingress"]["destinationPorts"] == [443]
    return


def test_flat_rule_port_ranges_become_port_lists():
    small = rule_spec_of(entry={"protocol": "TCP", "from_port": 8000,
                                "to_port": 8002}, direction="INGRESS",
                         index=0)
    full = rule_spec_of(entry={"protocol": "TCP", "from_port": 0,
                               "to_port": 65535}, direction="INGRESS",
                        index=1)
    icmp = rule_spec_of(entry={"protocol": "ICMP", "from_port": 0,
                               "to_port": 0}, direction="EGRESS", index=2)

    assert small.destination_ports == [8000, 8001, 8002]
    assert full.destination_ports is None
    assert icmp.destination_ports is None
    return


def test_rules_the_api_cannot_express_are_rejected():
    with testbase.raises(SemanticError):
        rule_spec_of(entry={"protocol": "TCP", "from_port": 30000,
                            "to_port": 32767}, direction="INGRESS", index=0)

    wrong_side = NebiusSecurityRuleSpec(protocol="TCP",
                                        destination_cidrs=["10.0.0.0/8"])
    with testbase.raises(SemanticError):
        wrong_side.to_wire(direction="INGRESS")

    too_many = NebiusSecurityRuleSpec(protocol="TCP",
                                      destination_ports=list(range(1, 10)))
    with testbase.raises(SemanticError):
        too_many.to_wire(direction="EGRESS")
    return


def test_security_group_delete_removes_rules_then_group():
    client = make_client()
    with rm_module.Mocker() as mock:
        register_token_exchange(mock=mock)
        register_done_operations(mock=mock)
        mock.get(url("/vpc/v1/security-groups/vpcsecuritygroup-1"),
                 json=_group())
        mock.get(url("/vpc/v1/security-rules"), json={"items": [
            _rule("vpcsecurityrule-1", "ingress", {"sourceCidrs": []})]})
        mock.delete(url("/vpc/v1/security-rules/vpcsecurityrule-1"),
                    json=operation("op-1", "vpcsecurityrule-1"))
        mock.delete(url("/vpc/v1/security-groups/vpcsecuritygroup-1"),
                    json=operation("op-2", "vpcsecuritygroup-1"))
        client.security_groups.delete(sg_id="vpcsecuritygroup-1")
        deletes = [r.path for r in mock.request_history
                   if r.method == "DELETE"]

    assert deletes == ["/vpc/v1/security-rules/vpcsecurityrule-1",
                       "/vpc/v1/security-groups/vpcsecuritygroup-1"]
    return


# ----------------------------------------------------------------------
# Instances
# ----------------------------------------------------------------------

def test_launch_sends_a_create_instance_request():
    client = make_client()
    key = client.ssh_keys.register(name="kp-a", public_key=SSH_KEY)
    spec = NebiusVmSpec(parent_id="project-1", name="vm-a",
                        platform="gpu-h100-sxm", preset="8gpu-128vcpu",
                        subnet_id="vpcsubnet-1", image_id="computeimage-1",
                        ssh_key_ids=[key.id],
                        security_group_ids=["vpcsecuritygroup-1"],
                        placement_group_id="computegpucluster-1",
                        boot_disk_size_bytes=100 * (1 << 30),
                        metadata={"user-data": "#cloud-config\nhostname: a\n"},
                        labels={"run": "r1"})
    with rm_module.Mocker() as mock:
        register_token_exchange(mock=mock)
        post = mock.post(url("/compute/v1/instances"),
                         json=operation("op-i", "computeinstance-1"))
        vm, handle = client.vms.launch(spec=spec)
        body = post.last_request.json()

    instance_spec = body["spec"]
    assert body["metadata"] == {"parentId": "project-1", "name": "vm-a",
                                "labels": {"run": "r1"}}
    assert instance_spec["resources"] == {"platform": "gpu-h100-sxm",
                                          "preset": "8gpu-128vcpu"}
    assert instance_spec["networkInterfaces"] == [{
        "name": "eth0", "subnetId": "vpcsubnet-1", "ipAddress": {},
        "securityGroups": [{"id": "vpcsecuritygroup-1"}],
    }]
    assert instance_spec["bootDisk"] == {
        "attachMode": "READ_WRITE",
        "managedDisk": {"name": "vm-a-boot", "spec": {
            "type": "NETWORK_SSD", "sizeBytes": str(100 * (1 << 30)),
            "sourceImageId": "computeimage-1"}},
    }
    assert instance_spec["gpuCluster"] == {"id": "computegpucluster-1"}
    assert instance_spec["cloudInitUserData"].startswith(
        "#cloud-config\nhostname: a\nssh_authorized_keys:\n")
    assert SSH_KEY in instance_spec["cloudInitUserData"]
    assert vm.id == "computeinstance-1"
    assert vm.security_group_ids == ["vpcsecuritygroup-1"]
    assert handle.operation_id == "op-i"
    assert handle.operations_leaf == "/compute/v1/instances/operations"
    return


def test_launch_takes_the_boot_disk_size_from_the_image():
    client = make_client()
    spec = NebiusVmSpec(parent_id="project-1", name="vm-a",
                        platform="cpu-d3", preset="4vcpu-16gb",
                        subnet_id="vpcsubnet-1", image_id="computeimage-1",
                        public_ip=True)
    with rm_module.Mocker() as mock:
        register_token_exchange(mock=mock)
        mock.get(url("/compute/v1/images/computeimage-1"), json={
            "metadata": {"id": "computeimage-1"},
            "spec": {"imageFamily": "ubuntu22.04-driverless"},
            "status": {"minDiskSizeBytes": "53687091200"}})
        post = mock.post(url("/compute/v1/instances"),
                         json=operation("op-i", "computeinstance-1"))
        client.vms.launch(spec=spec)
        body = post.last_request.json()

    disk_spec = body["spec"]["bootDisk"]["managedDisk"]["spec"]
    assert disk_spec["sizeBytes"] == "53687091200"
    assert body["spec"]["networkInterfaces"][0]["publicIpAddress"] == {}
    assert "securityGroups" not in body["spec"]["networkInterfaces"][0]
    assert "cloudInitUserData" not in body["spec"]
    return


def test_launch_checks_platform_and_preset_of_the_project():
    client = make_client()
    spec = NebiusVmSpec(parent_id="project-1", name="vm-a",
                        platform="gpu-h100-sxm", preset="1gpu-16vcpu",
                        subnet_id="vpcsubnet-1", image_id="computeimage-1",
                        region_id="eu-north1", boot_disk_size_bytes=1 << 30)
    with rm_module.Mocker() as mock:
        register_token_exchange(mock=mock)
        platforms = mock.get(url("/compute/v1/platforms"), json={"items": [
            {"metadata": {"id": "p-1", "name": "gpu-h100-sxm"},
             "spec": {"presets": [{"name": "8gpu-128vcpu-1600gb"}]}}]})
        post = mock.post(url("/compute/v1/instances"), json={})

        with testbase.raises(NebiusAcceleratorNotAvailableError):
            client.vms.launch(spec=spec)
        posted = post.called
        platform_query = query_of(platforms.last_request)

    assert posted is False
    assert platform_query["parentId"] == ["project-1"]
    return


def test_set_security_groups_updates_the_primary_interface():
    client = make_client()
    with rm_module.Mocker() as mock:
        register_token_exchange(mock=mock)
        mock.get(url("/compute/v1/instances/computeinstance-1"),
                 json=instance(security_groups=["vpcsecuritygroup-old"]))
        patch = mock.patch(url("/compute/v1/instances"), [
            {"json": operation("op-u1", "computeinstance-1")},
            {"json": operation("op-u2", "computeinstance-1")},
        ])

        handle = client.vms.set_security_groups(
            vm_id="computeinstance-1",
            security_group_ids=["vpcsecuritygroup-1", "vpcsecuritygroup-2"])
        first = patch.request_history[0]
        client.vms.set_security_groups(vm_id="computeinstance-1",
                                       security_group_ids=[])
        second = patch.request_history[1]

    body = first.json()
    assert body["metadata"]["id"] == "computeinstance-1"
    assert body["metadata"]["resourceVersion"] == "7"
    assert body["metadata"] == {"id": "computeinstance-1",
                                "parentId": "project-1",
                                "resourceVersion": "7"}
    assert "status" not in body
    assert list(body["spec"].keys()) == ["networkInterfaces"]
    assert body["spec"]["networkInterfaces"][0]["securityGroups"] == [
        {"id": "vpcsecuritygroup-1"}, {"id": "vpcsecuritygroup-2"}]
    assert "X-ResetMask" not in first.headers
    assert handle.operations_leaf == "/compute/v1/instances/operations"
    assert "securityGroups" not in second.json()["spec"][
        "networkInterfaces"][0]
    assert second.headers["X-ResetMask"] == \
        "spec.network_interfaces.0.security_groups"
    return


def test_disk_attach_and_detach_update_secondary_disks():
    client = make_client()
    with rm_module.Mocker() as mock:
        register_token_exchange(mock=mock)
        mock.get(url("/compute/v1/instances/computeinstance-1"), [
            {"json": instance()},
            {"json": instance(secondary=["computedisk-1"])},
            {"json": instance(secondary=["computedisk-1"],
                              state="STOPPED")},
        ])
        patch = mock.patch(url("/compute/v1/instances"),
                           json=operation("op-u", "computeinstance-1"))

        client.disks.attach(disk_id="computedisk-1",
                            instance_id="computeinstance-1")
        unchanged = client.disks.attach(disk_id="computedisk-1",
                                        instance_id="computeinstance-1")
        client.disks.detach(disk_id="computedisk-1",
                            instance_id="computeinstance-1")
        attach_req, detach_req = patch.request_history

    assert attach_req.json()["spec"] == {"secondaryDisks": [
        {"attachMode": "READ_WRITE", "existingDisk": {"id": "computedisk-1"}}]}
    assert unchanged.is_done() is True
    assert "spec" not in detach_req.json()
    assert detach_req.headers["X-ResetMask"] == "spec.secondary_disks"
    return


def test_detach_never_shifts_a_managed_secondary_disk():
    client = make_client()
    resource = instance(secondary=["computedisk-1"])
    resource["spec"]["secondaryDisks"].append(
        {"attachMode": "READ_WRITE",
         "managedDisk": {"name": "scratch", "spec": {"sizeBytes": "1"}}})
    with rm_module.Mocker() as mock:
        register_token_exchange(mock=mock)
        mock.get(url("/compute/v1/instances/computeinstance-1"),
                 json=resource)
        patch = mock.patch(url("/compute/v1/instances"), json={})

        with testbase.raises(NebiusApiError):
            client.vms.detach_disk(vm_id="computeinstance-1",
                                   disk_id="computedisk-1")
        patched = patch.called

    assert patched is False
    return


def test_attach_filesystem_adds_a_mount_tag():
    client = make_client()
    with rm_module.Mocker() as mock:
        register_token_exchange(mock=mock)
        mock.get(url("/compute/v1/instances/computeinstance-1"),
                 json=instance(state="STOPPED"))
        patch = mock.patch(url("/compute/v1/instances"),
                           json=operation("op-u", "computeinstance-1"))
        client.vms.attach_filesystem(vm_id="computeinstance-1",
                                     filesystem_id="computefilesystem-1",
                                     mount_tag="shared")
        body = patch.last_request.json()

    assert body["spec"] == {"filesystems": [{
        "attachMode": "READ_WRITE", "mountTag": "shared",
        "existingFilesystem": {"id": "computefilesystem-1"}}]}
    return


def test_vm_model_reads_the_instance_envelope():
    client = make_client()
    with rm_module.Mocker() as mock:
        register_token_exchange(mock=mock)
        mock.get(url("/compute/v1/instances"), json={"items": [
            instance(security_groups=["vpcsecuritygroup-1"],
                     secondary=["computedisk-1"])]})
        vms = client.vms.list(project_id="project-1")

    vm = vms[0]
    assert vm.id == "computeinstance-1"
    assert vm.platform == "gpu-h100-sxm"
    assert vm.preset == "8gpu-128vcpu"
    assert vm.subnet_id == "vpcsubnet-1"
    assert vm.security_group_ids == ["vpcsecuritygroup-1"]
    assert vm.private_ip == "10.0.1.5"
    assert vm.secondary_disk_ids == ["computedisk-1"]
    assert vm.status == "RUNNING"
    assert vm.metadata is None
    return


def test_terminate_uses_the_instance_path():
    client = make_client()
    with rm_module.Mocker() as mock:
        register_token_exchange(mock=mock)
        mock.delete(url("/compute/v1/instances/computeinstance-1"),
                    json=operation("op-t", "computeinstance-1"))
        mock.delete(url("/compute/v1/instances/gone"), status_code=404)
        handle = client.vms.terminate(vm_id="computeinstance-1")
        absent = client.vms.terminate(vm_id="gone")

    assert handle.operation_id == "op-t"
    assert handle.operations_leaf == "/compute/v1/instances/operations"
    assert absent is None
    return


# ----------------------------------------------------------------------
# Disks, GPU clusters, filesystems, mount targets, tags, ssh keys
# ----------------------------------------------------------------------

def test_disk_create_sends_a_disk_spec():
    client = make_client()
    spec = NebiusDiskSpec(parent_id="project-1", name="disk-a",
                          size_bytes=10_000_000_000, type="network-ssd-io-m3")
    with rm_module.Mocker() as mock:
        register_token_exchange(mock=mock)
        post = mock.post(url("/compute/v1/disks"),
                         json=operation("op-d", "computedisk-1"))
        disk, handle = client.disks.create(spec=spec)
        body = post.last_request.json()

    assert body == {"metadata": {"parentId": "project-1", "name": "disk-a"},
                    "spec": {"sizeBytes": "10000000000",
                             "type": "NETWORK_SSD_IO_M3"}}
    assert disk.id == "computedisk-1"
    assert handle.operations_leaf == "/compute/v1/disks/operations"
    return


def test_gpu_cluster_create_sends_the_fabric():
    client = make_client()
    with rm_module.Mocker() as mock:
        register_token_exchange(mock=mock)
        register_done_operations(mock=mock)
        mock.get(url("/compute/v1/gpu-clusters/get-by-name"),
                 status_code=404)
        post = mock.post(url("/compute/v1/gpu-clusters"),
                         json=operation("op-c", "computegpucluster-1"))
        mock.get(url("/compute/v1/gpu-clusters/computegpucluster-1"), json={
            "metadata": {"id": "computegpucluster-1", "name": "pg-a"},
            "spec": {"infinibandFabric": "fabric-3"}})

        pg = client.placement_groups.create(spec=NebiusPlacementGroupSpec(
            parent_id="project-1", name="pg-a", interconnect="infiniband",
            infiniband_fabric="fabric-3"))
        fabric_body = post.request_history[0].json()
        client.placement_groups.create(spec=NebiusPlacementGroupSpec(
            parent_id="project-1", name="pg-a", interconnect="infiniband"))
        generic_body = post.request_history[1].json()

    assert fabric_body["spec"] == {"infinibandFabric": "fabric-3"}
    assert generic_body["spec"] == {}
    assert pg.id == "computegpucluster-1"
    assert pg.interconnect == "fabric-3"
    return


def test_filesystem_create_sends_type_and_size():
    client = make_client()
    spec = NebiusFilesystemSpec(parent_id="project-1", name="fs-a",
                                size_bytes=1 << 40)
    with rm_module.Mocker() as mock:
        register_token_exchange(mock=mock)
        mock.get(url("/compute/v1/filesystems/get-by-name"), status_code=404)
        post = mock.post(url("/compute/v1/filesystems"),
                         json=operation("op-f", "computefilesystem-1"))
        fs, handle = client.filesystems.create(spec=spec)
        body = post.last_request.json()

    assert body["spec"] == {"sizeBytes": str(1 << 40), "type": "NETWORK_SSD"}
    assert fs.id == "computefilesystem-1"
    assert handle.operations_leaf == "/compute/v1/filesystems/operations"
    return


def test_mount_targets_are_unsupported():
    client = make_client()
    with testbase.raises(NotImplementedError):
        client.mount_targets.list(filesystem_id="computefilesystem-1")
    return


def test_tags_apply_updates_metadata_labels():
    client = make_client()
    with rm_module.Mocker() as mock:
        register_token_exchange(mock=mock)
        register_done_operations(mock=mock)
        mock.get(url("/vpc/v1/networks/vpcnetwork-1"), json=network())
        patch = mock.patch(url("/vpc/v1/networks"),
                           json=operation("op-l", "vpcnetwork-1"))
        client.tags.apply(resource_type="vpc", resource_id="vpcnetwork-1",
                          tags=[{"env": "ci"}, {"team": "infra"}])
        body = patch.last_request.json()

    assert body == {"metadata": {"id": "vpcnetwork-1",
                                 "parentId": "project-1",
                                 "resourceVersion": "3",
                                 "labels": {"env": "ci", "team": "infra"}}}
    return


def test_ssh_keys_are_a_client_side_registry():
    client = make_client()
    with rm_module.Mocker() as mock:
        first = client.ssh_keys.register(name="kp-a", public_key=SSH_KEY)
        again = client.ssh_keys.register(name="kp-a", public_key="other")
        listed = client.ssh_keys.list()
        client.ssh_keys.delete(key_id=first.id)
        after = client.ssh_keys.list()
        calls = len(mock.request_history)

    assert again is first
    assert [k.name for k in listed] == ["kp-a"]
    assert first.fingerprint == ssh_key_fingerprint(public_key=SSH_KEY)
    assert first.fingerprint.startswith("SHA256:")
    assert after == []
    assert calls == 0
    return


def test_user_data_rendering():
    assert render_user_data(user_data=None, public_keys=[]) is None
    assert render_user_data(user_data=None, public_keys=["ssh-rsa A b"]) == \
        '#cloud-config\nssh_authorized_keys:\n  - "ssh-rsa A b"\n'
    with testbase.raises(SemanticError):
        render_user_data(user_data="#!/bin/sh\necho hi\n",
                         public_keys=["ssh-rsa A b"])
    with testbase.raises(SemanticError):
        render_user_data(user_data="#cloud-config\nssh_authorized_keys: []\n",
                         public_keys=["ssh-rsa A b"])
    return


# ----------------------------------------------------------------------
# Review fixes (D80 independent review)
# ----------------------------------------------------------------------

def test_operation_code_absent_is_ok_and_unreadable_is_a_failure():
    absent = operation_outcome(payload={"id": "o", "status": {}})
    unreadable = operation_outcome(payload={"id": "o",
                                            "status": {"code": "oops"}})
    as_string = operation_outcome(payload={"id": "o",
                                           "status": {"code": "7"}})

    assert absent == ("DONE", None, 0)
    assert unreadable[0] == "FAILED"
    assert unreadable[2] is None
    assert as_string[0] == "FAILED"
    assert as_string[2] == 7
    return


def test_failed_operation_code_reaches_the_raised_error():
    client = make_client()
    with rm_module.Mocker() as mock:
        register_token_exchange(mock=mock)
        mock.delete(url("/compute/v1/disks/computedisk-1"),
                    json=operation("op-d", "computedisk-1"))
        mock.get(url("/compute/v1/disks/operations/op-d"),
                 json=operation("op-d", done=True, code=9,
                                message="disk is attached"))
        with testbase.raises(NebiusApiError) as caught:
            client.disks.delete(disk_id="computedisk-1")

    assert caught.value.code == 9
    assert "FAILED_PRECONDITION" in str(caught.value)
    return


def test_404_counts_as_absent_only_for_not_found():
    client = make_client()
    with rm_module.Mocker() as mock:
        register_token_exchange(mock=mock)
        mock.get(url("/compute/v1/disks/a"), status_code=404,
                 json={"code": 5, "message": "not found"})
        mock.get(url("/compute/v1/disks/b"), status_code=404, text="")
        mock.get(url("/compute/v1/disks/c"), status_code=404,
                 json={"code": 12, "message": "unknown route"})
        mock.delete(url("/compute/v1/disks/c"), status_code=404,
                    json={"code": 12, "message": "unknown route"})

        with testbase.raises(NebiusApiError) as caught_get:
            client.disks.get(disk_id="a")
        with testbase.raises(NebiusApiError):
            client.disks.get(disk_id="b")
        with testbase.raises(NebiusApiError) as caught_route:
            client.disks.get(disk_id="c")
        with testbase.raises(NebiusApiError) as caught_delete:
            client.disks.delete(disk_id="c")

    assert "was not found" in str(caught_get.value)
    assert caught_route.value.code == 12
    assert "was not found" not in str(caught_route.value)
    assert caught_delete.value.code == 12
    return


def _subnet_mocks(mock, existing_network):
    mock.get(url("/vpc/v1/networks/vpcnetwork-1"), json=network())
    mock.get(url("/vpc/v1/pools/vpcpool-1"), json=pool())
    mock.get(url("/vpc/v1/subnets/get-by-name"), json={
        "metadata": {"id": "vpcsubnet-9", "name": "sub-a",
                     "parentId": "project-1"},
        "spec": {"networkId": existing_network}})
    rtnval = mock.post(url("/vpc/v1/subnets"), json={})
    return rtnval


def test_subnet_name_is_looked_up_in_the_project():
    client = make_client()
    spec = NebiusSubnetSpec(vpc_id="vpcnetwork-1", name="sub-a",
                            ipv4_cidr_block="10.0.1.0/24", zone_id="z")
    with rm_module.Mocker() as mock:
        register_token_exchange(mock=mock)
        post = _subnet_mocks(mock, "vpcnetwork-1")
        same = client.subnets.create(spec=spec)
        lookup = [r for r in mock.request_history
                  if r.path.endswith("/get-by-name")][0]
        posted = post.called

    assert same.id == "vpcsubnet-9"
    assert posted is False
    assert query_of(lookup) == {"parentId": ["project-1"], "name": ["sub-a"]}
    return


def test_subnet_name_in_another_network_is_a_conflict():
    client = make_client()
    spec = NebiusSubnetSpec(vpc_id="vpcnetwork-1", name="sub-a",
                            ipv4_cidr_block="10.0.1.0/24", zone_id="z")
    with rm_module.Mocker() as mock:
        register_token_exchange(mock=mock)
        post = _subnet_mocks(mock, "vpcnetwork-other")
        with testbase.raises(NebiusApiError) as caught:
            client.subnets.create(spec=spec)
        posted = post.called

    assert caught.value.status == 409
    assert "vpcnetwork-other" in str(caught.value)
    assert posted is False
    return


def test_security_group_name_in_another_network_is_a_conflict():
    client = make_client()
    spec = NebiusSecurityGroupSpec(vpc_id="vpcnetwork-1", name="sg-a")
    with rm_module.Mocker() as mock:
        register_token_exchange(mock=mock)
        mock.get(url("/vpc/v1/networks/vpcnetwork-1"), json=network())
        lookup = mock.get(url("/vpc/v1/security-groups/get-by-name"), json={
            "metadata": {"id": "vpcsecuritygroup-9", "name": "sg-a"},
            "spec": {"networkId": "vpcnetwork-other"}})
        post = mock.post(url("/vpc/v1/security-groups"), json={})
        with testbase.raises(NebiusApiError) as caught:
            client.security_groups.create(spec=spec)
        posted = post.called
        lookup_query = query_of(lookup.last_request)

    assert caught.value.status == 409
    assert posted is False
    assert lookup_query["parentId"] == ["project-1"]
    return


def test_rule_cidrs_must_be_strict_ipv4_and_ports_need_tcp_or_udp():
    host_bits = NebiusSecurityRuleSpec(protocol="TCP",
                                       source_cidrs=["10.0.0.1/16"])
    ipv6 = NebiusSecurityRuleSpec(protocol="TCP", source_cidrs=["fd00::/8"])
    icmp_ports = NebiusSecurityRuleSpec(protocol="ICMP",
                                        destination_ports=[8])
    any_ports = NebiusSecurityRuleSpec(protocol="ANY", destination_ports=[22])
    icmp_flat = rule_spec_of(entry={"protocol": "icmp", "from_port": -1,
                                    "to_port": -1}, direction="INGRESS",
                             index=0)

    assert len(host_bits.find_problems(direction="INGRESS")) == 1
    assert len(ipv6.find_problems(direction="INGRESS")) == 1
    assert len(icmp_ports.find_problems(direction="INGRESS")) == 1
    assert len(any_ports.find_problems(direction="EGRESS")) == 1
    assert icmp_flat.destination_ports is None
    assert icmp_flat.find_problems(direction="INGRESS") == []
    return


def test_read_only_attachments_are_rejected():
    client = make_client()
    with rm_module.Mocker() as mock:
        with testbase.raises(SemanticError):
            client.vms.attach_disk(vm_id="computeinstance-1",
                                   disk_id="computedisk-1", read_only=True)
        with testbase.raises(SemanticError):
            client.vms.attach_filesystem(vm_id="computeinstance-1",
                                         filesystem_id="computefilesystem-1",
                                         mount_tag="shared", read_only=True)
        calls = len(mock.request_history)

    assert calls == 0
    return


def test_changes_needing_a_stopped_vm_refuse_a_running_one():
    client = make_client()
    with rm_module.Mocker() as mock:
        register_token_exchange(mock=mock)
        mock.get(url("/compute/v1/instances/computeinstance-1"),
                 json=instance(secondary=["computedisk-1"]))
        patch = mock.patch(url("/compute/v1/instances"), json={})
        stop = mock.post(url("/compute/v1/instances/stop"), json={})

        with testbase.raises(NebiusApiError) as caught:
            client.vms.detach_disk(vm_id="computeinstance-1",
                                   disk_id="computedisk-1")
        with testbase.raises(NebiusApiError):
            client.vms.attach_filesystem(vm_id="computeinstance-1",
                                         filesystem_id="computefilesystem-1",
                                         mount_tag="shared")
        patched = patch.called
        stopped = stop.called

    assert caught.value.code == 9
    assert "RUNNING" in str(caught.value)
    assert patched is False
    assert stopped is False
    return


def test_stop_if_running_stops_updates_then_starts():
    client = make_token_client()
    with rm_module.Mocker() as mock:
        register_token_exchange(mock=mock)
        register_done_operations(mock=mock)
        mock.get(url("/compute/v1/instances/computeinstance-1"), [
            {"json": instance()},
            {"json": instance(state="STOPPED")},
        ])
        mock.post(url("/compute/v1/instances/stop"),
                  json=operation("op-stop", "computeinstance-1"))
        mock.patch(url("/compute/v1/instances"),
                   json=operation("op-upd", "computeinstance-1"))
        mock.post(url("/compute/v1/instances/start"),
                  json=operation("op-start", "computeinstance-1"))

        handle = client.vms.attach_filesystem(
            vm_id="computeinstance-1", filesystem_id="computefilesystem-1",
            mount_tag="shared", stop_if_running=True)
        steps = [(r.method, r.path) for r in mock.request_history
                 if r.method != "GET" or "/operations/" in r.path]

    assert steps == [
        ("POST", "/compute/v1/instances/stop"),
        ("GET", "/compute/v1/instances/operations/op-stop"),
        ("PATCH", "/compute/v1/instances"),
        ("GET", "/compute/v1/instances/operations/op-upd"),
        ("POST", "/compute/v1/instances/start"),
    ]
    assert handle.operation_id == "op-start"
    return


def test_stop_if_running_starts_again_when_the_update_fails():
    client = make_client()
    with rm_module.Mocker() as mock:
        register_token_exchange(mock=mock)
        register_done_operations(mock=mock)
        mock.get(url("/compute/v1/instances/computeinstance-1"), [
            {"json": instance(secondary=["computedisk-1"])},
            {"json": instance(secondary=["computedisk-1"],
                              state="STOPPED")},
        ])
        mock.post(url("/compute/v1/instances/stop"),
                  json=operation("op-stop", "computeinstance-1"))
        mock.patch(url("/compute/v1/instances"), status_code=400,
                   json={"code": 3, "message": "bad update"})
        start = mock.post(url("/compute/v1/instances/start"),
                          json=operation("op-start", "computeinstance-1"))

        with testbase.raises(NebiusApiError) as caught:
            client.vms.detach_disk(vm_id="computeinstance-1",
                                   disk_id="computedisk-1",
                                   stop_if_running=True)
        started = start.called

    assert caught.value.code == 3
    assert started is True
    return


def test_launch_attaches_disks_and_filesystems_at_create():
    client = make_client()
    spec = NebiusVmSpec(parent_id="project-1", name="vm-a",
                        platform="cpu-d3", preset="4vcpu-16gb",
                        subnet_id="vpcsubnet-1", image_id="computeimage-1",
                        boot_disk_size_bytes=1 << 30,
                        secondary_disk_ids=["computedisk-1"],
                        filesystems=[{"filesystem_id": "computefilesystem-1",
                                      "mount_tag": "shared"}])
    with rm_module.Mocker() as mock:
        register_token_exchange(mock=mock)
        post = mock.post(url("/compute/v1/instances"),
                         json=operation("op-i", "computeinstance-1"))
        client.vms.launch(spec=spec)
        body = post.last_request.json()

    assert body["spec"]["secondaryDisks"] == [
        {"attachMode": "READ_WRITE", "existingDisk": {"id": "computedisk-1"}}]
    assert body["spec"]["filesystems"] == [
        {"attachMode": "READ_WRITE", "mountTag": "shared",
         "existingFilesystem": {"id": "computefilesystem-1"}}]
    return


def test_launch_rejects_bad_filesystem_mounts():
    client = make_client()
    base = {"parent_id": "project-1", "name": "vm-a", "platform": "cpu-d3",
            "preset": "4vcpu-16gb", "subnet_id": "vpcsubnet-1",
            "image_id": "computeimage-1", "boot_disk_size_bytes": 1 << 30}
    bad_mounts = [
        [{"filesystem_id": "computefilesystem-1", "mount_tag": "x" * 38}],
        [{"filesystem_id": "fs-1", "mount_tag": "a"},
         {"filesystem_id": "fs-2", "mount_tag": "a"}],
        [{"filesystem_id": "fs-1"}],
    ]
    with rm_module.Mocker() as mock:
        for mounts in bad_mounts:
            with testbase.raises(SemanticError):
                client.vms.launch(spec=NebiusVmSpec(filesystems=mounts,
                                                    **base))
        calls = len(mock.request_history)

    assert calls == 0
    return


def test_ssh_user_puts_keys_under_a_users_entry():
    plain = render_user_data(user_data=None, public_keys=["ssh-rsa A b"],
                             ssh_user="ops")
    with_sudo = render_user_data(user_data="#cloud-config\nhostname: a\n",
                                 public_keys=["ssh-rsa A b"],
                                 ssh_user="ops", ssh_user_sudo=True)

    assert plain == ('#cloud-config\nusers:\n  - name: "ops"\n'
                     '    shell: /bin/bash\n    ssh_authorized_keys:\n'
                     '      - "ssh-rsa A b"\n')
    assert "sudo" not in plain
    assert '    sudo: "ALL=(ALL) NOPASSWD:ALL"\n' in with_sudo
    assert with_sudo.startswith("#cloud-config\nhostname: a\nusers:\n")
    for bad in ("root", "admin", "Bad User"):
        with testbase.raises(SemanticError):
            render_user_data(user_data=None, public_keys=["k"], ssh_user=bad)
    with testbase.raises(SemanticError):
        render_user_data(user_data="#cloud-config\nusers: []\n",
                         public_keys=["k"], ssh_user="ops")
    return


def test_create_reads_the_resource_id_from_the_finished_operation():
    client = make_client()
    spec = NebiusDiskSpec(parent_id="project-1", name="disk-a",
                          size_bytes=1 << 30, type="ssd")
    with rm_module.Mocker() as mock:
        register_token_exchange(mock=mock)
        mock.post(url("/compute/v1/disks"), json=operation("op-d"))
        mock.get(url("/compute/v1/disks/operations/op-d"), [
            {"json": operation("op-d")},
            {"json": operation("op-d", "computedisk-7", done=True)},
        ])
        disk, handle = client.disks.create(spec=spec)

    assert disk.id == "computedisk-7"
    assert handle.resource_id == "computedisk-7"
    return
