"""
    .. module:: vpcsgroup
        :platform: Darwin, Linux, Unix, Windows
        :synopsis: Module that contains the :class:`VpcsGroup` api group
                   exposing the Nebius VPC lifecycle endpoints.

    .. moduleauthor:: Myron Walker <myron.walker@gmail.com>
"""

__author__ = "Myron Walker"
__copyright__ = "Copyright 2026, Code Craft AI LLC"
__credits__ = []


import logging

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
from ccai.restclient.nebius.exceptions.nebiusexceptions import NebiusApiError
from ccai.restclient.nebius.model.nebiusvpc import NebiusVpc
from ccai.restclient.nebius.nebiuswire import (
    id_list_of, new_metadata, section_of
)
from ccai.restclient.nebius.specs.nebiusvpcspec import NebiusVpcSpec


def pool_name_of(*, network_name: str) -> str:
    """
        Name of the private IPv4 pool :meth:`VpcsGroup.create` makes for a
        network.

        :param network_name: The network name.

        :returns: ``<network_name>-pool``.
    """
    rtnval = "{}-pool".format(network_name)
    return rtnval


def pool_cidrs_of(*, pool: Dict[str, Any]) -> List[str]:
    """
        Collect the CIDRs of a ``nebius.vpc.v1.Pool``: ``status.cidrs`` when
        present, else ``spec.cidrs[].cidr``.

        :param pool: The pool JSON.

        :returns: The CIDR strings.
    """
    out: List[str] = []
    status = section_of(resource=pool, name="status")
    for cidr in status.get("cidrs", None) or []:
        if isinstance(cidr, str):
            out.append(cidr)
    if len(out) > 0:
        return out

    spec = section_of(resource=pool, name="spec")
    for entry in spec.get("cidrs", None) or []:
        if isinstance(entry, dict) and isinstance(entry.get("cidr", None),
                                                  str):
            out.append(entry["cidr"])
    return out


class VpcsGroup(RestApiGroup):
    """
        :class:`VpcsGroup` exposes the Nebius network lifecycle
        (``nebius.vpc.v1.NetworkService``, ``/vpc/v1/networks``) — create
        (idempotent by name within a project), get, list (cursor-paged), and
        delete (no-op on an unknown id).

        A Nebius network has no CIDR of its own; its private addresses come
        from IP pools (``nebius.vpc.v1.Pool``, ``/vpc/v1/pools``).  ``create``
        therefore makes a private IPv4 pool ``<name>-pool`` holding
        ``spec.ipv4_cidr_block`` and a network that uses it; ``delete``
        removes that pool after the network.
    """

    NETWORKS_LEAF = "/vpc/v1/networks"
    POOLS_LEAF = "/vpc/v1/pools"

    def list(self, *, project_id: str,
             aspects: Optional[AspectsNebius] = None
             ) -> List[NebiusVpc]:
        """
            List every network of a project
            (``GET /vpc/v1/networks?parentId=``).

            The models carry ``pool_ids``; ``ipv4_cidr_block`` is not resolved
            here (use :meth:`get`).

            :param project_id: The Nebius project (parent) identifier.
            :param aspects: Behaviour control for the call; ``None`` uses
                the client's aspects.

            :returns: A list of :class:`NebiusVpc` models.

            :raises: :class:`SemanticError` when ``project_id`` is empty.
        """
        if project_id is None or len(project_id) == 0:
            raise SemanticError("'project_id' must be a non-empty string.")

        raw_items = list_resources(client=self.client,
                                   leaf=self.NETWORKS_LEAF,
                                   params={"parentId": project_id},
                                   aspects=aspects, action="list vpcs")
        out: List[NebiusVpc] = []
        for entry in raw_items:
            out.append(NebiusVpc.from_resource(entry))
        rtnval = out
        return rtnval

    def get(self, *, vpc_id: str,
            aspects: Optional[AspectsNebius] = None) -> NebiusVpc:
        """
            Read one network and resolve the CIDRs of its private pools.

            :param vpc_id: The Nebius network identifier.
            :param aspects: Behaviour control for the call; ``None`` uses
                the client's aspects.

            :returns: A :class:`NebiusVpc` with ``ipv4_cidr_blocks`` set.

            :raises: :class:`SemanticError` when ``vpc_id`` is empty;
                :class:`NebiusApiError` when the network does not exist.
        """
        if vpc_id is None or len(vpc_id) == 0:
            raise SemanticError("'vpc_id' must be a non-empty string.")

        resource = get_resource(client=self.client,
                                collection_leaf=self.NETWORKS_LEAF,
                                resource_id=vpc_id, aspects=aspects,
                                action="get vpc")
        if resource is None:
            raise NebiusApiError(
                "Nebius network {!r} was not found.".format(vpc_id),
                status=404)

        cidrs = self._network_cidrs(network=resource, aspects=aspects)
        rtnval = NebiusVpc.from_resource(resource, ipv4_cidr_blocks=cidrs)
        return rtnval

    def find_by_name(self, *, project_id: str, name: str,
                     aspects: Optional[AspectsNebius] = None
                     ) -> Optional[NebiusVpc]:
        """
            Find a network by name within a project
            (``GET /vpc/v1/networks/get-by-name``).

            :param project_id: The Nebius project identifier.
            :param name: The network name to match.
            :param aspects: Behaviour control for the call; ``None`` uses
                the client's aspects.

            :returns: The matching :class:`NebiusVpc`, or ``None``.
        """
        resource = get_resource_by_name(client=self.client,
                                        collection_leaf=self.NETWORKS_LEAF,
                                        parent_id=project_id, name=name,
                                        aspects=aspects,
                                        action="find vpc by name")
        rtnval: Optional[NebiusVpc] = None
        if resource is not None:
            cidrs = self._network_cidrs(network=resource, aspects=aspects)
            rtnval = NebiusVpc.from_resource(resource, ipv4_cidr_blocks=cidrs)
        return rtnval

    def create(self, *, spec: NebiusVpcSpec,
               aspects: Optional[AspectsNebius] = None
               ) -> NebiusVpc:
        """
            Create a network idempotently and wait for it to be created.

            An existing network of the same name within the same project is
            returned unchanged.  Otherwise a private IPv4 pool
            ``<name>-pool`` holding ``spec.ipv4_cidr_block`` is created (or an
            existing one of that name reused), then the network
            (``POST /vpc/v1/pools``, ``POST /vpc/v1/networks``).  When the
            network cannot be created, a pool this call created is deleted
            again.

            :param spec: The :class:`NebiusVpcSpec` request payload.
            :param aspects: Behaviour control for the call; ``None`` uses
                the client's aspects.

            :returns: The created or pre-existing :class:`NebiusVpc`.

            :raises: :class:`NebiusApiError` when a call or operation fails,
                or an existing ``<name>-pool`` does not hold
                ``spec.ipv4_cidr_block``.
        """
        existing = self.find_by_name(project_id=spec.parent_id,
                                     name=spec.name, aspects=aspects)
        if existing is not None:
            rtnval = existing
            return rtnval

        client = self.client
        pool_name = pool_name_of(network_name=spec.name)
        pool_created = False

        pool = get_resource_by_name(client=client,
                                    collection_leaf=self.POOLS_LEAF,
                                    parent_id=spec.parent_id, name=pool_name,
                                    aspects=aspects,
                                    action="find vpc pool by name")
        if pool is not None:
            pool_id = section_of(resource=pool, name="metadata").get("id")
            if spec.ipv4_cidr_block not in pool_cidrs_of(pool=pool):
                raise NebiusApiError(
                    "Nebius pool {!r} ({}) exists but does not hold {}.".format(
                        pool_name, pool_id, spec.ipv4_cidr_block))
        else:
            pool_body: Dict[str, Any] = {
                "metadata": new_metadata(parent_id=spec.parent_id,
                                         name=pool_name, labels=spec.labels),
                "spec": {
                    "version": "IPV4",
                    "visibility": "PRIVATE",
                    "cidrs": [{"cidr": spec.ipv4_cidr_block}],
                },
            }
            pool_handle = start_operation(
                client=client, method="POST", leaf=self.POOLS_LEAF,
                json_body=pool_body,
                operations_leaf=self.POOLS_LEAF + "/operations",
                aspects=aspects, action="create vpc pool")
            wait_for_success(handle=pool_handle, aspects=aspects,
                             action="create vpc pool")
            pool_id = pool_handle.resource_id
            pool_created = True
            if pool_id is None:
                raise NebiusApiError(
                    "Nebius pool creation did not name the pool it created."
                )

        network_body: Dict[str, Any] = {
            "metadata": new_metadata(parent_id=spec.parent_id,
                                     name=spec.name, labels=spec.labels),
            "spec": {"ipv4PrivatePools": {"pools": [{"id": pool_id}]}},
        }
        try:
            network_handle = start_operation(
                client=client, method="POST", leaf=self.NETWORKS_LEAF,
                json_body=network_body,
                operations_leaf=self.NETWORKS_LEAF + "/operations",
                aspects=aspects, action="create vpc")
            wait_for_success(handle=network_handle, aspects=aspects,
                             action="create vpc")
        except Exception:
            if pool_created is True:
                self._delete_pool_quietly(pool_id=pool_id, aspects=aspects)
            raise

        network_id = network_handle.resource_id
        resource = None
        if network_id is not None:
            resource = get_resource(client=client,
                                    collection_leaf=self.NETWORKS_LEAF,
                                    resource_id=network_id, aspects=aspects,
                                    action="get created vpc")
        if resource is None:
            raise NebiusApiError(
                "Nebius network {!r} was not readable after creation.".format(
                    spec.name))

        rtnval = NebiusVpc.from_resource(
            resource, ipv4_cidr_blocks=[spec.ipv4_cidr_block])
        return rtnval

    def delete(self, *, vpc_id: str,
               aspects: Optional[AspectsNebius] = None) -> None:
        """
            Delete a network and wait for the deletion; then delete the pool
            :meth:`create` made for it (``<name>-pool``), if the network used
            one.  A missing network is treated as already removed.

            :param vpc_id: The Nebius network identifier.
            :param aspects: Behaviour control for the call; ``None`` uses
                the client's aspects.

            :returns: ``None``.

            :raises: :class:`SemanticError` when ``vpc_id`` is empty.
        """
        if vpc_id is None or len(vpc_id) == 0:
            raise SemanticError("'vpc_id' must be a non-empty string.")

        client = self.client
        network = get_resource(client=client,
                               collection_leaf=self.NETWORKS_LEAF,
                               resource_id=vpc_id, aspects=aspects,
                               action="get vpc for delete")
        if network is None:
            return

        network_name = section_of(resource=network,
                                  name="metadata").get("name", None)
        private_pools = section_of(resource=section_of(resource=network,
                                                       name="spec"),
                                   name="ipv4PrivatePools")
        pool_ids = id_list_of(entries=private_pools.get("pools", None))

        delete_resource(client=client, collection_leaf=self.NETWORKS_LEAF,
                        resource_id=vpc_id, aspects=aspects,
                        action="delete vpc")

        if network_name is None:
            return
        own_pool_name = pool_name_of(network_name=network_name)
        for pool_id in pool_ids:
            pool = get_resource(client=client,
                                collection_leaf=self.POOLS_LEAF,
                                resource_id=pool_id, aspects=aspects,
                                action="get vpc pool for delete")
            if pool is None:
                continue
            pool_name = section_of(resource=pool,
                                   name="metadata").get("name", None)
            if pool_name == own_pool_name:
                delete_resource(client=client,
                                collection_leaf=self.POOLS_LEAF,
                                resource_id=pool_id, aspects=aspects,
                                action="delete vpc pool")
        return

    def _network_cidrs(self, *, network: Dict[str, Any],
                       aspects: Optional[AspectsNebius]) -> List[str]:
        """
            Resolve the private CIDRs of a network through its pools.

            :param network: The network JSON.
            :param aspects: Behaviour control for the calls.

            :returns: The CIDRs of every readable private pool, in order.
        """
        private_pools = section_of(resource=section_of(resource=network,
                                                       name="spec"),
                                   name="ipv4PrivatePools")
        out: List[str] = []
        for pool_id in id_list_of(entries=private_pools.get("pools", None)):
            pool = get_resource(client=self.client,
                                collection_leaf=self.POOLS_LEAF,
                                resource_id=pool_id, aspects=aspects,
                                action="get vpc pool")
            if pool is not None:
                out.extend(pool_cidrs_of(pool=pool))
        rtnval = out
        return rtnval

    def _delete_pool_quietly(self, *, pool_id: str,
                             aspects: Optional[AspectsNebius]) -> None:
        """
            Delete a pool during cleanup after a failed network creation.  A
            failure to delete is reported in the log and does not replace the
            original error.

            :param pool_id: The pool identifier.
            :param aspects: Behaviour control for the call.

            :returns: ``None``.
        """
        try:
            delete_resource(client=self.client,
                            collection_leaf=self.POOLS_LEAF,
                            resource_id=pool_id, aspects=aspects,
                            action="delete vpc pool after failed create")
        except Exception as xcpt:
            resolved = self.client.resolve_aspects(aspects=aspects)
            logger = resolved.logger
            if logger is None:
                logger = logging.getLogger(__name__)
            logger.warning(
                "Nebius pool %s was not deleted after a failed network "
                "creation: %s", pool_id, xcpt)
        return
