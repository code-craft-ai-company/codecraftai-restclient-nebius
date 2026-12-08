"""
    .. module:: subnetsgroup
        :platform: Darwin, Linux, Unix, Windows
        :synopsis: Module that contains the :class:`SubnetsGroup` api group
                   exposing the Nebius subnet lifecycle endpoints.

    .. moduleauthor:: Myron Walker <myron.walker@gmail.com>
"""

__author__ = "Myron Walker"
__copyright__ = "Copyright 2026, Code Craft AI LLC"
__credits__ = []


import ipaddress
import os

from typing import Any, Dict, List, Optional

from ccai.errors.exceptions import SemanticError

from ccai.restclient.base.restapigroup import RestApiGroup

from ccai.restclient.nebius.aspectsnebius import (
    AspectsNebius
)
from ccai.restclient.nebius.apigroups.groupsupport import (
    delete_resource, get_resource, get_resource_by_name, list_resources,
    start_operation, wait_for_success
)
from ccai.restclient.nebius.exceptions.nebiusexceptions import (
    NebiusApiError, NebiusCidrValidationError
)
from ccai.restclient.nebius.model.nebiussubnet import NebiusSubnet
from ccai.restclient.nebius.model.nebiusvpc import NebiusVpc
from ccai.restclient.nebius.nebiuswire import new_metadata, section_of
from ccai.restclient.nebius.specs.nebiussubnetspec import NebiusSubnetSpec


def cidr_contained(*, parent_cidr: str, child_cidr: str) -> bool:
    """
        Return whether ``child_cidr`` is fully contained in ``parent_cidr``.

        :param parent_cidr: The containing CIDR block string.
        :param child_cidr: The candidate child CIDR block string.

        :returns: ``True`` when the child is a subnet of the parent;
            ``False`` when the two belong to different address families.

        :raises: :class:`NebiusCidrValidationError` when either string
            fails to parse as a CIDR network.
    """
    try:
        parent_net = ipaddress.ip_network(parent_cidr, strict=False)
        child_net = ipaddress.ip_network(child_cidr, strict=False)
    except (TypeError, ValueError) as xcpt:
        err_msg_lines = ["Failed to parse a CIDR block."]
        err_msg_lines.append("PARENT: {!r}".format(parent_cidr))
        err_msg_lines.append("CHILD: {!r}".format(child_cidr))
        err_msg_lines.append("CAUSE: {}".format(xcpt))
        err_msg = os.linesep.join(err_msg_lines)
        raise NebiusCidrValidationError(err_msg) from None

    if child_net.version != parent_net.version:
        rtnval = False
        return rtnval

    rtnval = child_net.subnet_of(parent_net)
    return rtnval


class SubnetsGroup(RestApiGroup):
    """
        :class:`SubnetsGroup` exposes the Nebius subnet lifecycle
        (``nebius.vpc.v1.SubnetService``, ``/vpc/v1/subnets``) — create
        (idempotent by name, with CIDR-containment validation against the
        owning network's pools), list (cursor-paged), and delete (no-op on an
        unknown id).
    """

    SUBNETS_LEAF = "/vpc/v1/subnets"

    def list(self, *, vpc_id: str,
             aspects: Optional[AspectsNebius] = None
             ) -> List[NebiusSubnet]:
        """
            List every subnet of a network
            (``GET /vpc/v1/subnets/list-by-network?networkId=``).

            :param vpc_id: The Nebius network identifier.
            :param aspects: Behaviour control for the call; ``None`` uses
                the client's aspects.

            :returns: A list of :class:`NebiusSubnet` models.

            :raises: :class:`SemanticError` when ``vpc_id`` is empty.
        """
        if vpc_id is None or len(vpc_id) == 0:
            raise SemanticError("'vpc_id' must be a non-empty string.")

        raw_items = list_resources(client=self.client,
                                   leaf=self.SUBNETS_LEAF + "/list-by-network",
                                   params={"networkId": vpc_id},
                                   aspects=aspects, action="list subnets")
        out: List[NebiusSubnet] = []
        for entry in raw_items:
            out.append(NebiusSubnet.from_resource(entry))
        rtnval = out
        return rtnval

    def find_by_name(self, *, vpc_id: str, name: str,
                     aspects: Optional[AspectsNebius] = None
                     ) -> Optional[NebiusSubnet]:
        """
            Find a subnet by name within a network.

            :param vpc_id: The Nebius network identifier.
            :param name: The subnet name to match.
            :param aspects: Behaviour control for the call; ``None`` uses
                the client's aspects.

            :returns: The matching :class:`NebiusSubnet`, or ``None``.
        """
        existing = self.list(vpc_id=vpc_id, aspects=aspects)
        rtnval: Optional[NebiusSubnet] = None
        for subnet in existing:
            if subnet.name == name:
                rtnval = subnet
                break
        return rtnval

    def _get_vpc(self, *, vpc_id: str,
                 aspects: Optional[AspectsNebius]) -> NebiusVpc:
        """
            Fetch the owning network with its pool CIDRs, which bound subnet
            validation, and its project, the subnet's parent.

            :param vpc_id: The Nebius network identifier.
            :param aspects: Behaviour control for the call; ``None`` uses
                the client's aspects.

            :returns: The :class:`NebiusVpc` model.
        """
        rtnval = self.client.vpcs.get(vpc_id=vpc_id, aspects=aspects)
        return rtnval

    def create(self, *, spec: NebiusSubnetSpec,
               aspects: Optional[AspectsNebius] = None
               ) -> NebiusSubnet:
        """
            Create a subnet idempotently and wait for it to be created.

            The subnet CIDR is validated for containment within one of the
            owning network's pool CIDRs before any create request is issued
            (a network whose pools could not be resolved is left to the
            service to validate).  Subnet names are unique per project, so an
            existing subnet of the same name is looked up in the network's
            project (``GET /vpc/v1/subnets/get-by-name``): one in the same
            network is returned unchanged, one in another network is a
            conflict.  The subnet is created in the
            network's project with ``spec.ipv4_cidr_block`` as its private
            CIDR (``spec.ipv4PrivatePools{useNetworkPools: false, pools:
            [{cidrs: [{cidr}]}]}``).  ``spec.zone_id`` is not sent: Nebius
            subnets have no zone.

            :param spec: The :class:`NebiusSubnetSpec` request payload.
            :param aspects: Behaviour control for the call; ``None`` uses
                the client's aspects.

            :returns: The created or pre-existing :class:`NebiusSubnet`.

            :raises: :class:`NebiusCidrValidationError` when the subnet
                CIDR is not contained within the network's CIDRs;
                :class:`NebiusApiError` when a call or operation fails, or
                (status 409) when the project already has a subnet of that
                name in another network.
        """
        owning_vpc = self._get_vpc(vpc_id=spec.vpc_id, aspects=aspects)
        vpc_cidrs = owning_vpc.ipv4_cidr_blocks or []
        if len(vpc_cidrs) > 0:
            contained = False
            for vpc_cidr in vpc_cidrs:
                if cidr_contained(parent_cidr=vpc_cidr,
                                  child_cidr=spec.ipv4_cidr_block):
                    contained = True
                    break
            if contained is False:
                err_msg_lines = [
                    "Subnet CIDR is not contained within the VPC CIDR."
                ]
                err_msg_lines.append("VPC_CIDR: {}".format(
                    ", ".join(vpc_cidrs)))
                err_msg_lines.append("SUBNET_CIDR: {}".format(
                    spec.ipv4_cidr_block))
                err_msg = os.linesep.join(err_msg_lines)
                raise NebiusCidrValidationError(err_msg)

        if owning_vpc.parent_id is None:
            raise NebiusApiError(
                "Nebius network {!r} carries no parent project.".format(
                    spec.vpc_id))

        client = self.client
        existing = get_resource_by_name(client=client,
                                        collection_leaf=self.SUBNETS_LEAF,
                                        parent_id=owning_vpc.parent_id,
                                        name=spec.name, aspects=aspects,
                                        action="find subnet by name")
        if existing is not None:
            existing_network = section_of(resource=existing,
                                          name="spec").get("networkId", None)
            if existing_network != spec.vpc_id:
                err_msg_lines = [
                    "A Nebius subnet of this name already exists in the "
                    "project, in another network."
                ]
                err_msg_lines.append("NAME: {}".format(spec.name))
                err_msg_lines.append("PROJECT: {}".format(
                    owning_vpc.parent_id))
                err_msg_lines.append("WANTED_NETWORK: {}".format(spec.vpc_id))
                err_msg_lines.append("EXISTING_NETWORK: {}".format(
                    existing_network))
                err_msg = os.linesep.join(err_msg_lines)
                raise NebiusApiError(err_msg, status=409)
            rtnval = NebiusSubnet.from_resource(existing)
            return rtnval

        body: Dict[str, Any] = {
            "metadata": new_metadata(parent_id=owning_vpc.parent_id,
                                     name=spec.name, labels=spec.labels),
            "spec": {
                "networkId": spec.vpc_id,
                "ipv4PrivatePools": {
                    "useNetworkPools": False,
                    "pools": [{"cidrs": [{"cidr": spec.ipv4_cidr_block}]}],
                },
            },
        }
        handle = start_operation(client=client, method="POST",
                                 leaf=self.SUBNETS_LEAF, json_body=body,
                                 operations_leaf=self.SUBNETS_LEAF
                                 + "/operations",
                                 aspects=aspects, action="create subnet")
        wait_for_success(handle=handle, aspects=aspects,
                         action="create subnet")

        resource = None
        if handle.resource_id is not None:
            resource = get_resource(client=client,
                                    collection_leaf=self.SUBNETS_LEAF,
                                    resource_id=handle.resource_id,
                                    aspects=aspects,
                                    action="get created subnet")
        if resource is None:
            raise NebiusApiError(
                "Nebius subnet {!r} was not readable after creation.".format(
                    spec.name))
        rtnval = NebiusSubnet.from_resource(resource)
        return rtnval

    def delete(self, *, subnet_id: str,
               aspects: Optional[AspectsNebius] = None) -> None:
        """
            Delete a subnet and wait for the deletion.  A 404 is treated as
            already-removed.

            :param subnet_id: The Nebius subnet identifier.
            :param aspects: Behaviour control for the call; ``None`` uses
                the client's aspects.

            :returns: ``None``.

            :raises: :class:`SemanticError` when ``subnet_id`` is empty.
        """
        if subnet_id is None or len(subnet_id) == 0:
            raise SemanticError("'subnet_id' must be a non-empty string.")

        delete_resource(client=self.client, collection_leaf=self.SUBNETS_LEAF,
                        resource_id=subnet_id, aspects=aspects,
                        action="delete subnet")
        return
