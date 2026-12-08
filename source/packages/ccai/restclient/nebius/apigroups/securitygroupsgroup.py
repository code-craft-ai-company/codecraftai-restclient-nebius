"""
    .. module:: securitygroupsgroup
        :platform: Darwin, Linux, Unix, Windows
        :synopsis: Module that contains the :class:`SecurityGroupsGroup` api
                   group exposing the Nebius security-group endpoints.

    .. moduleauthor:: Myron Walker <myron.walker@gmail.com>
"""

__author__ = "Myron Walker"
__copyright__ = "Copyright 2026, Code Craft AI LLC"
__credits__ = []


import logging
import os

from typing import Any, Dict, List, Optional, Tuple, Union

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
from ccai.restclient.nebius.model.nebiussecuritygroup import (
    NebiusSecurityGroup
)
from ccai.restclient.nebius.model.nebiussecurityrule import (
    NebiusSecurityRule
)
from ccai.restclient.nebius.nebiuswire import new_metadata, section_of
from ccai.restclient.nebius.specs.nebiussecuritygroupspec import (
    NebiusSecurityGroupSpec
)
from ccai.restclient.nebius.specs.nebiussecurityrulespec import (
    SECURITY_RULE_EGRESS, SECURITY_RULE_INGRESS, NebiusSecurityRuleSpec,
    rule_identity, rule_name_of, wanted_rules
)


SecurityRuleInput = Union[Dict[str, Any], NebiusSecurityRuleSpec]


class SecurityGroupsGroup(RestApiGroup):
    """
        :class:`SecurityGroupsGroup` exposes the Nebius security-group
        lifecycle (``nebius.vpc.v1.SecurityGroupService``,
        ``/vpc/v1/security-groups``) and its rules
        (``nebius.vpc.v1.SecurityRuleService``, ``/vpc/v1/security-rules``):
        create (idempotent by name), rule-set replacement, get, list, and
        delete (no-op on an unknown id).

        Nebius rules are resources whose parent is the group, and every rule
        field is immutable (nebius/vpc/v1/security_rule.proto).
        :meth:`set_rules` therefore compares the wanted rules with the
        existing ones, creates the missing rules first and then deletes the
        ones no longer wanted, waiting for each operation (Nebius does not run
        concurrent operations on one resource).
    """

    GROUPS_LEAF = "/vpc/v1/security-groups"
    RULES_LEAF = "/vpc/v1/security-rules"
    NETWORKS_LEAF = "/vpc/v1/networks"

    def list(self, *, vpc_id: str,
             aspects: Optional[AspectsNebius] = None
             ) -> List[NebiusSecurityGroup]:
        """
            List every security group of a network
            (``GET /vpc/v1/security-groups/list-by-network?networkId=``).
            The models' rule lists are not read (``None``).

            :param vpc_id: The Nebius network identifier.
            :param aspects: Behaviour control for the call; ``None`` uses
                the client's aspects.

            :returns: A list of :class:`NebiusSecurityGroup` models.

            :raises: :class:`SemanticError` when ``vpc_id`` is empty.
        """
        if vpc_id is None or len(vpc_id) == 0:
            raise SemanticError("'vpc_id' must be a non-empty string.")

        raw_items = list_resources(client=self.client,
                                   leaf=self.GROUPS_LEAF + "/list-by-network",
                                   params={"networkId": vpc_id},
                                   aspects=aspects,
                                   action="list security groups")
        out: List[NebiusSecurityGroup] = []
        for entry in raw_items:
            out.append(NebiusSecurityGroup.from_resource(entry))
        rtnval = out
        return rtnval

    def find_by_name(self, *, vpc_id: str, name: str,
                     aspects: Optional[AspectsNebius] = None
                     ) -> Optional[NebiusSecurityGroup]:
        """
            Find a security group by name within a network.

            :param vpc_id: The Nebius network identifier.
            :param name: The security-group name to match.
            :param aspects: Behaviour control for the call; ``None`` uses
                the client's aspects.

            :returns: The matching :class:`NebiusSecurityGroup` (rules not
                read), or ``None``.
        """
        existing = self.list(vpc_id=vpc_id, aspects=aspects)
        rtnval: Optional[NebiusSecurityGroup] = None
        for sg in existing:
            if sg.name == name:
                rtnval = sg
                break
        return rtnval

    def get(self, *, sg_id: str,
            aspects: Optional[AspectsNebius] = None) -> NebiusSecurityGroup:
        """
            Read a security group and its rules.

            :param sg_id: The Nebius security-group identifier.
            :param aspects: Behaviour control for the call; ``None`` uses
                the client's aspects.

            :returns: The :class:`NebiusSecurityGroup`, with
                ``ingress_rules``/``egress_rules`` holding
                :class:`NebiusSecurityRule` models.

            :raises: :class:`SemanticError` when ``sg_id`` is empty;
                :class:`NebiusApiError` when the group does not exist.
        """
        if sg_id is None or len(sg_id) == 0:
            raise SemanticError("'sg_id' must be a non-empty string.")

        resource = get_resource(client=self.client,
                                collection_leaf=self.GROUPS_LEAF,
                                resource_id=sg_id, aspects=aspects,
                                action="get security group")
        if resource is None:
            raise NebiusApiError(
                "Nebius security group {!r} was not found.".format(sg_id),
                status=404)

        rules = self.list_rules(sg_id=sg_id, aspects=aspects)
        ingress: List[NebiusSecurityRule] = []
        egress: List[NebiusSecurityRule] = []
        for rule in rules:
            if rule.direction == SECURITY_RULE_EGRESS:
                egress.append(rule)
            else:
                ingress.append(rule)

        rtnval = NebiusSecurityGroup.from_resource(resource,
                                                   ingress_rules=ingress,
                                                   egress_rules=egress)
        return rtnval

    def list_rules(self, *, sg_id: str,
                   aspects: Optional[AspectsNebius] = None
                   ) -> List[NebiusSecurityRule]:
        """
            List the rules of a security group
            (``GET /vpc/v1/security-rules?parentId=<group>``).

            :param sg_id: The Nebius security-group identifier.
            :param aspects: Behaviour control for the call; ``None`` uses
                the client's aspects.

            :returns: A list of :class:`NebiusSecurityRule` models.

            :raises: :class:`SemanticError` when ``sg_id`` is empty.
        """
        if sg_id is None or len(sg_id) == 0:
            raise SemanticError("'sg_id' must be a non-empty string.")

        raw_items = list_resources(client=self.client, leaf=self.RULES_LEAF,
                                   params={"parentId": sg_id},
                                   aspects=aspects,
                                   action="list security rules")
        out: List[NebiusSecurityRule] = []
        for entry in raw_items:
            out.append(NebiusSecurityRule.from_resource(entry))
        rtnval = out
        return rtnval

    def create(self, *, spec: NebiusSecurityGroupSpec,
               aspects: Optional[AspectsNebius] = None
               ) -> NebiusSecurityGroup:
        """
            Create a security group idempotently, with its rules, and wait for
            it to be created.

            Security-group names are unique per project, so an existing group
            of the same name is looked up in the network's project (``GET
            /vpc/v1/security-groups/get-by-name``): one in the same network is
            returned unchanged (its rules are read, not changed), one in
            another network is a conflict.
            Otherwise the group is created in the network's project
            (``POST /vpc/v1/security-groups``) and each rule of
            ``spec.ingress_rules`` / ``spec.egress_rules`` becomes a
            ``SecurityRule`` under it.  When a rule cannot be created, the
            new group and the rules already made are deleted again.

            Entries may be :class:`NebiusSecurityRuleSpec` instances or flat
            rule dicts (see
            :mod:`ccai.restclient.nebius.specs.nebiussecurityrulespec`); all
            are validated before any request.

            :param spec: The :class:`NebiusSecurityGroupSpec` payload.
            :param aspects: Behaviour control for the call; ``None`` uses
                the client's aspects.

            :returns: The created or pre-existing
                :class:`NebiusSecurityGroup` with its rules.

            :raises: :class:`SemanticError` when a rule is invalid;
                :class:`NebiusApiError` when a call or operation fails, or
                (status 409) when the project already has a group of that
                name in another network.
        """
        wanted = wanted_rules(ingress=spec.ingress_rules,
                              egress=spec.egress_rules)

        client = self.client
        network = get_resource(client=client,
                               collection_leaf=self.NETWORKS_LEAF,
                               resource_id=spec.vpc_id, aspects=aspects,
                               action="get vpc for security group")
        parent_id = section_of(resource=network,
                               name="metadata").get("parentId", None)
        if network is None or parent_id is None:
            raise NebiusApiError(
                "Nebius network {!r} was not found or has no project.".format(
                    spec.vpc_id))

        existing = get_resource_by_name(client=client,
                                        collection_leaf=self.GROUPS_LEAF,
                                        parent_id=parent_id, name=spec.name,
                                        aspects=aspects,
                                        action="find security group by name")
        if existing is not None:
            existing_network = section_of(resource=existing,
                                          name="spec").get("networkId", None)
            if existing_network != spec.vpc_id:
                err_msg_lines = [
                    "A Nebius security group of this name already exists in "
                    "the project, in another network."
                ]
                err_msg_lines.append("NAME: {}".format(spec.name))
                err_msg_lines.append("PROJECT: {}".format(parent_id))
                err_msg_lines.append("WANTED_NETWORK: {}".format(spec.vpc_id))
                err_msg_lines.append("EXISTING_NETWORK: {}".format(
                    existing_network))
                err_msg = os.linesep.join(err_msg_lines)
                raise NebiusApiError(err_msg, status=409)
            existing_id = section_of(resource=existing,
                                     name="metadata").get("id", None)
            rtnval = self.get(sg_id=existing_id, aspects=aspects)
            return rtnval

        body: Dict[str, Any] = {
            "metadata": new_metadata(parent_id=parent_id, name=spec.name,
                                     labels=spec.labels),
            "spec": {"networkId": spec.vpc_id},
        }
        handle = start_operation(client=client, method="POST",
                                 leaf=self.GROUPS_LEAF, json_body=body,
                                 operations_leaf=self.GROUPS_LEAF
                                 + "/operations",
                                 aspects=aspects,
                                 action="create security group")
        wait_for_success(handle=handle, aspects=aspects,
                         action="create security group")
        sg_id = handle.resource_id
        if sg_id is None:
            raise NebiusApiError(
                "Nebius security-group creation did not name the group."
            )

        try:
            for direction, wire in wanted:
                self._create_rule(sg_id=sg_id, direction=direction,
                                  wire=wire, aspects=aspects)
        except Exception:
            self._delete_group_quietly(sg_id=sg_id, aspects=aspects)
            raise

        rtnval = self.get(sg_id=sg_id, aspects=aspects)
        return rtnval

    def set_rules(self, *, sg_id: str,
                  ingress: Optional[List[SecurityRuleInput]] = None,
                  egress: Optional[List[SecurityRuleInput]] = None,
                  aspects: Optional[AspectsNebius] = None
                  ) -> NebiusSecurityGroup:
        """
            Replace the ingress and egress rule sets of a security group.

            ``None`` means an empty list for that direction.  An existing rule
            that matches a wanted one (same direction, access, protocol,
            CIDRs, peer group and ports; also priority and type when the
            wanted rule sets them) is kept; missing rules are created
            (``POST /vpc/v1/security-rules``), then the rules no longer
            wanted are deleted.  A repeated call with the same rules changes
            nothing.

            :param sg_id: The Nebius security-group identifier.
            :param ingress: Replacement ingress rules.
            :param egress: Replacement egress rules.
            :param aspects: Behaviour control for the call; ``None`` uses
                the client's aspects.

            :returns: The updated :class:`NebiusSecurityGroup` with its rules.

            :raises: :class:`SemanticError` when ``sg_id`` is empty or a rule
                is invalid; :class:`NebiusApiError` when a call or operation
                fails.
        """
        if sg_id is None or len(sg_id) == 0:
            raise SemanticError("'sg_id' must be a non-empty string.")

        wanted = wanted_rules(ingress=ingress if ingress is not None else [],
                              egress=egress if egress is not None else [])

        existing = self.list_rules(sg_id=sg_id, aspects=aspects)
        to_create, to_delete = self._plan_rules(wanted=wanted,
                                                existing=existing)

        for direction, wire in to_create:
            self._create_rule(sg_id=sg_id, direction=direction, wire=wire,
                              aspects=aspects)
        for rule in to_delete:
            delete_resource(client=self.client,
                            collection_leaf=self.RULES_LEAF,
                            resource_id=rule.id, aspects=aspects,
                            action="delete security rule")

        rtnval = self.get(sg_id=sg_id, aspects=aspects)
        return rtnval

    def delete(self, *, sg_id: str,
               aspects: Optional[AspectsNebius] = None) -> None:
        """
            Delete a security group: its rules first, then the group, waiting
            for each deletion.  A missing group is treated as already removed.

            :param sg_id: The Nebius security-group identifier.
            :param aspects: Behaviour control for the call; ``None`` uses
                the client's aspects.

            :returns: ``None``.

            :raises: :class:`SemanticError` when ``sg_id`` is empty.
        """
        if sg_id is None or len(sg_id) == 0:
            raise SemanticError("'sg_id' must be a non-empty string.")

        group = get_resource(client=self.client,
                             collection_leaf=self.GROUPS_LEAF,
                             resource_id=sg_id, aspects=aspects,
                             action="get security group for delete")
        if group is None:
            return

        for rule in self.list_rules(sg_id=sg_id, aspects=aspects):
            delete_resource(client=self.client,
                            collection_leaf=self.RULES_LEAF,
                            resource_id=rule.id, aspects=aspects,
                            action="delete security rule")
        delete_resource(client=self.client, collection_leaf=self.GROUPS_LEAF,
                        resource_id=sg_id, aspects=aspects,
                        action="delete security group")
        return

    @staticmethod
    def _plan_rules(*, wanted: List[Tuple[str, Dict[str, Any]]],
                    existing: List[NebiusSecurityRule]
                    ) -> Tuple[List[Tuple[str, Dict[str, Any]]],
                               List[NebiusSecurityRule]]:
        """
            Decide which wanted rules to create and which existing rules to
            delete.

            :param wanted: ``(direction, spec JSON)`` pairs.
            :param existing: The group's current rules.

            :returns: A tuple of the rules to create and the rules to delete.
        """
        unmatched = list(existing)
        to_create: List[Tuple[str, Dict[str, Any]]] = []
        planned: List[str] = []

        for direction, wire in wanted:
            compare_priority = "priority" in wire
            compare_type = "type" in wire
            identity = rule_identity(wire=wire, direction=direction,
                                     compare_priority=compare_priority,
                                     compare_type=compare_type)

            match_index = None
            for index, rule in enumerate(unmatched):
                if rule.direction != direction or rule.spec is None:
                    continue
                rule_key = rule_identity(wire=rule.spec, direction=direction,
                                         compare_priority=compare_priority,
                                         compare_type=compare_type)
                if rule_key == identity:
                    match_index = index
                    break

            if match_index is not None:
                unmatched.pop(match_index)
            elif identity not in planned:
                planned.append(identity)
                to_create.append((direction, wire))

        rtnval = (to_create, unmatched)
        return rtnval

    def _create_rule(self, *, sg_id: str, direction: str,
                     wire: Dict[str, Any],
                     aspects: Optional[AspectsNebius]) -> str:
        """
            Create one rule under a group and wait for it.

            :param sg_id: The security-group identifier (the rule's parent).
            :param direction: ``INGRESS`` or ``EGRESS``.
            :param wire: The rule's ``SecurityRuleSpec`` JSON.
            :param aspects: Behaviour control for the call.

            :returns: The new rule's identifier (``""`` when the operation did
                not name it).
        """
        body: Dict[str, Any] = {
            "metadata": new_metadata(parent_id=sg_id,
                                     name=rule_name_of(wire=wire,
                                                       direction=direction),
                                     labels=None),
            "spec": wire,
        }
        handle = start_operation(client=self.client, method="POST",
                                 leaf=self.RULES_LEAF, json_body=body,
                                 operations_leaf=self.RULES_LEAF
                                 + "/operations",
                                 aspects=aspects,
                                 action="create security rule")
        wait_for_success(handle=handle, aspects=aspects,
                         action="create security rule")
        rtnval = handle.resource_id or ""
        return rtnval

    def _delete_group_quietly(self, *, sg_id: str,
                              aspects: Optional[AspectsNebius]) -> None:
        """
            Delete a group (and its rules) during cleanup after a failed
            create.  A failure is logged and does not replace the original
            error.

            :param sg_id: The security-group identifier.
            :param aspects: Behaviour control for the call.

            :returns: ``None``.
        """
        try:
            self.delete(sg_id=sg_id, aspects=aspects)
        except Exception as xcpt:
            resolved = self.client.resolve_aspects(aspects=aspects)
            logger = resolved.logger
            if logger is None:
                logger = logging.getLogger(__name__)
            err_msg_lines = [
                "Nebius security group was not deleted after a failed create."
            ]
            err_msg_lines.append("SECURITY GROUP: {}".format(sg_id))
            err_msg_lines.append("CAUSE: {}".format(xcpt))
            logger.warning(os.linesep.join(err_msg_lines))
        return


__all__ = [
    "SECURITY_RULE_EGRESS", "SECURITY_RULE_INGRESS", "SecurityGroupsGroup",
    "SecurityRuleInput",
]
