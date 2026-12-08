"""
    .. module:: nebiussecurityrulespec
        :platform: Darwin, Linux, Unix, Windows
        :synopsis: Hand-authored typed Nebius API request payload
                   :class:`NebiusSecurityRuleSpec` for one security rule.

    Nebius security rules are resources of their own whose parent is a
    security group (``nebius.vpc.v1.SecurityRule``, github.com/nebius/api
    ``nebius/vpc/v1/security_rule.proto``; REST ``POST /vpc/v1/security-rules``).
    Their ``spec`` (``SecurityRuleSpec``) is::

        access     ALLOW | DENY                      (required)
        protocol   ANY | TCP | UDP | ICMP            (required)
        priority   0..1000                           (optional, server default)
        type       STATEFUL | STATELESS              (optional, server default)
        ingress    {sourceCidrs[<=8], sourceSecurityGroupId,
                    destinationPorts[<=8, 1..65535]}
        egress     {destinationCidrs[<=8], destinationSecurityGroupId,
                    destinationPorts[<=8, 1..65535]}

    ``ingress`` and ``egress`` are a oneof; every field is IMMUTABLE, so a
    changed rule is replaced (deleted and created).  Ports are a list of single
    ports, not a range.

    :func:`rule_spec_of` also accepts the flat rule dicts earlier releases of
    this client took (``access``, ``protocol``, ``from_port``/``to_port``,
    ``source_cidrs``/``source_security_group_id`` or
    ``destination_cidrs``/``destination_security_group_id``,
    ``description``) and converts them: a port range becomes the list of its
    ports when it holds at most 8 ports, a full range (or no range) matches all
    ports, and ``description`` is dropped (a rule has no description field).

    .. moduleauthor:: Myron Walker <myron.walker@gmail.com>
"""

__author__ = "Myron Walker"
__copyright__ = "Copyright 2026, Code Craft AI LLC"
__credits__ = []


import hashlib
import ipaddress
import json
import os

from typing import Any, Dict, List, Optional, Tuple

from ccai.errors.exceptions import SemanticError

from ccai.restclient.base.schemaobject import SchemaObject
from ccai.restclient.base.schemafield import Field


SECURITY_RULE_INGRESS = "INGRESS"
SECURITY_RULE_EGRESS = "EGRESS"
SECURITY_RULE_DIRECTIONS = frozenset({
    SECURITY_RULE_INGRESS, SECURITY_RULE_EGRESS,
})

# nebius.vpc.v1.RuleAccessAction, RuleProtocol and RuleType values.
SECURITY_RULE_ACCESS_VALUES = frozenset({"ALLOW", "DENY"})
SECURITY_RULE_PROTOCOLS = frozenset({"ANY", "TCP", "UDP", "ICMP"})

# Protocols a rule may list ports for: "Port filtering applies to TCP and UDP
# only. ANY and ICMP don't support port filtering."
# (https://docs.nebius.com/vpc/security-groups/overview.md).
SECURITY_RULE_PORT_PROTOCOLS = frozenset({"TCP", "UDP"})
SECURITY_RULE_TYPES = frozenset({"STATEFUL", "STATELESS"})

# Limits from the buf.validate rules of security_rule.proto.
SECURITY_RULE_PORT_MIN = 1
SECURITY_RULE_PORT_MAX = 65535
SECURITY_RULE_MAX_PORTS = 8
SECURITY_RULE_MAX_CIDRS = 8
SECURITY_RULE_PRIORITY_MIN = 0
SECURITY_RULE_PRIORITY_MAX = 1000

# Flat-dict keys that belong to one direction only.
_INGRESS_ONLY_KEYS = ("source_cidrs", "source_security_group_id")
_EGRESS_ONLY_KEYS = ("destination_cidrs", "destination_security_group_id")


class NebiusSecurityRuleSpec(SchemaObject):
    """
        One Nebius security rule (``nebius.vpc.v1.SecurityRuleSpec``).

        Ingress rules name their peer with ``source_cidrs`` and/or
        ``source_security_group_id``; egress rules with ``destination_cidrs``
        and/or ``destination_security_group_id``.  ``destination_ports`` is a
        list of up to 8 single ports for both directions; leave it unset to
        match every port.  ``priority`` and ``type`` are sent only when set
        (the service applies its defaults otherwise).  ``direction`` is
        checked against the list the rule is passed in and decides which
        oneof member (``ingress``/``egress``) is sent.
    """

    direction = Field(Optional[str], required=False, default=None,
                      description="INGRESS or EGRESS.")
    access = Field(str, required=False, default="ALLOW",
                   description="ALLOW or DENY.")
    protocol = Field(str, required=True,
                     description="ANY, TCP, UDP or ICMP.")
    priority = Field(Optional[int], required=False, default=None,
                     description="0..1000; lower is evaluated first.")
    type = Field(Optional[str], required=False, default=None,
                 description="STATEFUL or STATELESS.")
    destination_ports = Field(Optional[list], required=False, default=None)
    source_cidrs = Field(Optional[list], required=False, default=None)
    source_security_group_id = Field(Optional[str], required=False,
                                     default=None)
    destination_cidrs = Field(Optional[list], required=False, default=None)
    destination_security_group_id = Field(Optional[str], required=False,
                                          default=None)

    def find_problems(self, *, direction: str) -> List[str]:
        """
            List what is wrong with the rule for the given direction.

            :param direction: ``INGRESS`` or ``EGRESS``.

            :returns: One line per problem; empty when the rule is valid.

            :raises: :class:`SemanticError` when ``direction`` is not
                ``INGRESS`` or ``EGRESS``.
        """
        if direction not in SECURITY_RULE_DIRECTIONS:
            err_msg = "'direction' must be one of {}, got {!r}.".format(
                sorted(SECURITY_RULE_DIRECTIONS), direction)
            raise SemanticError(err_msg)

        problems: List[str] = []

        if self.direction is not None:
            own_direction = str(self.direction).strip().upper()
            if own_direction != direction:
                problems.append(
                    "direction is {!r} but the rule is in the {} list.".format(
                        self.direction, direction))

        if _upper_or_none(self.access) not in SECURITY_RULE_ACCESS_VALUES:
            problems.append("access must be one of {}, got {!r}.".format(
                sorted(SECURITY_RULE_ACCESS_VALUES), self.access))

        if _upper_or_none(self.protocol) not in SECURITY_RULE_PROTOCOLS:
            problems.append("protocol must be one of {}, got {!r}.".format(
                sorted(SECURITY_RULE_PROTOCOLS), self.protocol))

        if self.type is not None and \
                _upper_or_none(self.type) not in SECURITY_RULE_TYPES:
            problems.append("type must be one of {}, got {!r}.".format(
                sorted(SECURITY_RULE_TYPES), self.type))

        if self.priority is not None:
            if isinstance(self.priority, bool) or \
                    not isinstance(self.priority, int) or \
                    self.priority < SECURITY_RULE_PRIORITY_MIN or \
                    self.priority > SECURITY_RULE_PRIORITY_MAX:
                problems.append("priority must be an int in {}..{}, got "
                                "{!r}.".format(SECURITY_RULE_PRIORITY_MIN,
                                               SECURITY_RULE_PRIORITY_MAX,
                                               self.priority))

        problems.extend(self._port_problems())

        protocol = _upper_or_none(self.protocol)
        if protocol in SECURITY_RULE_PROTOCOLS and \
                protocol not in SECURITY_RULE_PORT_PROTOCOLS and \
                self.destination_ports is not None and \
                len(self.destination_ports) > 0:
            problems.append(
                "destination_ports are not allowed with protocol {}; Nebius "
                "filters ports for TCP and UDP only.".format(protocol))

        if direction == SECURITY_RULE_INGRESS:
            wrong_keys = _EGRESS_ONLY_KEYS
            cidr_key = "source_cidrs"
            sg_key = "source_security_group_id"
        else:
            wrong_keys = _INGRESS_ONLY_KEYS
            cidr_key = "destination_cidrs"
            sg_key = "destination_security_group_id"

        for key in wrong_keys:
            if getattr(self, key, None) is not None:
                problems.append("{} is not valid on an {} rule.".format(
                    key, direction.lower()))

        problems.extend(self._cidr_problems(key=cidr_key))

        sg_id = getattr(self, sg_key, None)
        if sg_id is not None and (not isinstance(sg_id, str)
                                  or len(sg_id) == 0):
            problems.append("{} must be a non-empty string.".format(sg_key))

        rtnval = problems
        return rtnval

    def to_wire(self, *, direction: str) -> Dict[str, Any]:
        """
            Validate the rule for the list it is sent in and build its
            ``SecurityRuleSpec`` JSON.

            :param direction: ``INGRESS`` or ``EGRESS``.

            :returns: The ``spec`` JSON object of a CreateSecurityRuleRequest.

            :raises: :class:`SemanticError` when the rule is malformed or does
                not fit ``direction``.
        """
        problems = self.find_problems(direction=direction)
        if len(problems) > 0:
            err_msg_lines = [
                "Invalid Nebius security rule for the {} list.".format(
                    direction)
            ]
            err_msg_lines.append("PROBLEMS:")
            for problem in problems:
                err_msg_lines.append("    {}".format(problem))
            err_msg = os.linesep.join(err_msg_lines)
            raise SemanticError(err_msg)

        match: Dict[str, Any] = {}
        if direction == SECURITY_RULE_INGRESS:
            if self.source_cidrs is not None:
                match["sourceCidrs"] = list(self.source_cidrs)
            if self.source_security_group_id is not None:
                match["sourceSecurityGroupId"] = self.source_security_group_id
        else:
            if self.destination_cidrs is not None:
                match["destinationCidrs"] = list(self.destination_cidrs)
            if self.destination_security_group_id is not None:
                match["destinationSecurityGroupId"] = \
                    self.destination_security_group_id
        if self.destination_ports is not None and \
                len(self.destination_ports) > 0:
            match["destinationPorts"] = list(self.destination_ports)

        wire: Dict[str, Any] = {
            "access": _upper_or_none(self.access),
            "protocol": _upper_or_none(self.protocol),
            direction.lower(): match,
        }
        if self.priority is not None:
            wire["priority"] = self.priority
        if self.type is not None:
            wire["type"] = _upper_or_none(self.type)

        rtnval = wire
        return rtnval

    def _port_problems(self) -> List[str]:
        """
            Check the port list.

            :returns: One line per problem.
        """
        problems: List[str] = []
        ports = self.destination_ports
        if ports is None:
            return problems
        if not isinstance(ports, (list, tuple)):
            problems.append("destination_ports must be a list of ints.")
            return problems
        if len(ports) > SECURITY_RULE_MAX_PORTS:
            problems.append("destination_ports holds {} ports; Nebius allows "
                            "at most {}.".format(len(ports),
                                                 SECURITY_RULE_MAX_PORTS))
        for port in ports:
            if isinstance(port, bool) or not isinstance(port, int):
                problems.append("port {!r} is not an int.".format(port))
            elif port < SECURITY_RULE_PORT_MIN or \
                    port > SECURITY_RULE_PORT_MAX:
                problems.append("port {} is outside {}..{}.".format(
                    port, SECURITY_RULE_PORT_MIN, SECURITY_RULE_PORT_MAX))
        return problems

    def _cidr_problems(self, *, key: str) -> List[str]:
        """
            Check that a CIDR list holds at most 8 IPv4 networks written as
            prefixes with no host bits set (security_rule.proto: "Each value
            must be a valid IPv4 CIDR", ``isIpPrefix(true)``).

            :param key: ``source_cidrs`` or ``destination_cidrs``.

            :returns: One line per problem.
        """
        problems: List[str] = []
        cidrs = getattr(self, key, None)
        if cidrs is None:
            return problems
        if not isinstance(cidrs, (list, tuple)):
            problems.append("{} must be a list of CIDR strings.".format(key))
            return problems
        if len(cidrs) > SECURITY_RULE_MAX_CIDRS:
            problems.append("{} holds {} CIDRs; Nebius allows at most "
                            "{}.".format(key, len(cidrs),
                                         SECURITY_RULE_MAX_CIDRS))
        for cidr in cidrs:
            if not isinstance(cidr, str):
                problems.append("{} entry {!r} is not a string.".format(
                    key, cidr))
                continue
            try:
                ipaddress.IPv4Network(cidr, strict=True)
            except ValueError:
                problems.append(
                    "{} entry {!r} is not a valid IPv4 CIDR (network address "
                    "with no host bits set, e.g. 10.0.0.0/16).".format(
                        key, cidr))
        return problems


def _upper_or_none(value: Any) -> Optional[str]:
    """
        Upper-case and strip a string value.

        :param value: The value.

        :returns: The upper-cased string, or ``None`` for ``None``.
    """
    rtnval: Optional[str] = None
    if value is not None:
        rtnval = str(value).strip().upper()
    return rtnval


def _ports_of_range(*, from_port: Any, to_port: Any,
                    direction: str, index: int) -> Optional[List[int]]:
    """
        Convert a flat-dict ``from_port``/``to_port`` range into a Nebius port
        list.

        :param from_port: The first port, or ``None``.
        :param to_port: The last port, or ``None``.
        :param direction: The rule list, for error messages.
        :param index: The rule's index, for error messages.

        :returns: ``None`` (all ports) for no range, a ``0``-``0`` range or a
            range covering 1..65535 (or 0..65535); otherwise the list of the
            range's ports.

        :raises: :class:`SemanticError` when the range is malformed or holds
            more than 8 ports (Nebius rules list single ports, at most 8).
    """
    if from_port is None and to_port is None:
        rtnval: Optional[List[int]] = None
        return rtnval

    bad = False
    for value in (from_port, to_port):
        if value is None or isinstance(value, bool) or \
                not isinstance(value, int):
            bad = True
    if bad is True or from_port > to_port or from_port < 0 or \
            to_port > SECURITY_RULE_PORT_MAX:
        err_msg = ("{} rule {}: from_port/to_port must be ints with "
                   "0 <= from_port <= to_port <= 65535, got {!r}..{!r}."
                   ).format(direction, index, from_port, to_port)
        raise SemanticError(err_msg)

    if (from_port == 0 and to_port == 0) or \
            (from_port <= SECURITY_RULE_PORT_MIN
             and to_port == SECURITY_RULE_PORT_MAX):
        rtnval = None
        return rtnval

    first = max(from_port, SECURITY_RULE_PORT_MIN)
    count = to_port - first + 1
    if count > SECURITY_RULE_MAX_PORTS:
        err_msg = ("{} rule {}: the port range {}..{} holds {} ports; a "
                   "Nebius security rule lists at most {} single ports "
                   "(nebius.vpc.v1.RuleIngress/RuleEgress destination_ports)."
                   ).format(direction, index, from_port, to_port, count,
                            SECURITY_RULE_MAX_PORTS)
        raise SemanticError(err_msg)

    rtnval = list(range(first, to_port + 1))
    return rtnval


def rule_spec_of(*, entry: Any, direction: str,
                 index: int) -> NebiusSecurityRuleSpec:
    """
        Turn one entry of an ``ingress``/``egress`` rule list into a
        :class:`NebiusSecurityRuleSpec`.

        :param entry: A :class:`NebiusSecurityRuleSpec`, or a flat rule dict
            (see the module documentation).
        :param direction: ``INGRESS`` or ``EGRESS``, the list it is in.
        :param index: The entry's index, for error messages.

        :returns: The typed rule.

        :raises: :class:`SemanticError` when the entry is neither, or cannot
            be expressed as a Nebius rule.
    """
    if isinstance(entry, NebiusSecurityRuleSpec):
        rtnval = entry
        return rtnval

    if not isinstance(entry, dict):
        err_msg = ("{} rule {} must be a dict or a NebiusSecurityRuleSpec, "
                   "got {}.").format(direction, index, type(entry).__name__)
        raise SemanticError(err_msg)

    ports = entry.get("destination_ports", None)
    from_port = entry.get("from_port", None)
    to_port = entry.get("to_port", None)
    if _upper_or_none(entry.get("protocol", None)) in ("ANY", "ICMP") and \
            from_port == -1 and to_port == -1:
        # The "-1 = no port" spelling some clouds use for ICMP/any rules;
        # Nebius rules for these protocols carry no ports.
        from_port = None
        to_port = None
    if ports is None:
        ports = _ports_of_range(from_port=from_port, to_port=to_port,
                                direction=direction, index=index)

    rtnval = NebiusSecurityRuleSpec(
        direction=entry.get("direction", None),
        access=entry.get("access", "ALLOW"),
        protocol=entry.get("protocol", None),
        priority=entry.get("priority", None),
        type=entry.get("type", None),
        destination_ports=ports,
        source_cidrs=entry.get("source_cidrs", None),
        source_security_group_id=entry.get("source_security_group_id", None),
        destination_cidrs=entry.get("destination_cidrs", None),
        destination_security_group_id=entry.get(
            "destination_security_group_id", None),
    )
    return rtnval


def rule_identity(*, wire: Dict[str, Any], direction: str,
                  compare_priority: bool, compare_type: bool) -> str:
    """
        Build a canonical identity string for a rule ``spec``, used to decide
        whether an existing rule already is a wanted one.

        CIDR and port lists compare as sets.  ``priority`` and ``type`` take
        part only when asked (a wanted rule that leaves them to the service's
        default matches any existing value).

        :param wire: A ``SecurityRuleSpec`` JSON object.
        :param direction: ``INGRESS`` or ``EGRESS``.
        :param compare_priority: Whether ``priority`` is part of the identity.
        :param compare_type: Whether ``type`` is part of the identity.

        :returns: The identity string.
    """
    match = wire.get(direction.lower(), None)
    if not isinstance(match, dict):
        match = {}

    cidr_key = "sourceCidrs" if direction == SECURITY_RULE_INGRESS \
        else "destinationCidrs"
    peer_key = "sourceSecurityGroupId" if direction == SECURITY_RULE_INGRESS \
        else "destinationSecurityGroupId"

    ports = []
    for port in match.get("destinationPorts", None) or []:
        ports.append(int(port))

    identity: Dict[str, Any] = {
        "direction": direction,
        "access": _upper_or_none(wire.get("access", None)),
        "protocol": _upper_or_none(wire.get("protocol", None)),
        "cidrs": sorted(str(c) for c in (match.get(cidr_key, None) or [])),
        "peer": match.get(peer_key, None) or None,
        "ports": sorted(set(ports)),
    }
    if compare_priority is True:
        identity["priority"] = wire.get("priority", None)
    if compare_type is True:
        identity["type"] = _upper_or_none(wire.get("type", None))

    rtnval = json.dumps(identity, sort_keys=True)
    return rtnval


def rule_name_of(*, wire: Dict[str, Any], direction: str) -> str:
    """
        Derive a deterministic rule name from its full spec, so a repeated
        ``set_rules`` names the same rule the same way.

        The name fits ``^[a-zA-Z0-9][-_./a-zA-Z0-9]{1,254}$``, the pattern
        CreateSecurityRuleRequest enforces on ``metadata.name``.

        :param wire: The ``SecurityRuleSpec`` JSON object.
        :param direction: ``INGRESS`` or ``EGRESS``.

        :returns: A name such as ``ingress-3f1c2a9b7d4e5f60``.
    """
    identity = rule_identity(wire=wire, direction=direction,
                             compare_priority=True, compare_type=True)
    digest = hashlib.sha256(identity.encode("utf-8")).hexdigest()[:16]
    rtnval = "{}-{}".format(direction.lower(), digest)
    return rtnval


def wanted_rules(*, ingress: Optional[List[Any]], egress: Optional[List[Any]]
                 ) -> List[Tuple[str, Dict[str, Any]]]:
    """
        Validate and serialize both rule lists.

        :param ingress: Ingress entries, or ``None``.
        :param egress: Egress entries, or ``None``.

        :returns: ``(direction, spec JSON)`` pairs, ingress first, order kept.

        :raises: :class:`SemanticError` when an entry is invalid.
    """
    out: List[Tuple[str, Dict[str, Any]]] = []
    for direction, entries in ((SECURITY_RULE_INGRESS, ingress),
                               (SECURITY_RULE_EGRESS, egress)):
        if entries is None:
            continue
        if not isinstance(entries, (list, tuple)):
            err_msg = "{} rules must be a list, got {}.".format(
                direction, type(entries).__name__)
            raise SemanticError(err_msg)
        for index, entry in enumerate(entries):
            rule = rule_spec_of(entry=entry, direction=direction, index=index)
            out.append((direction, rule.to_wire(direction=direction)))
    rtnval = out
    return rtnval
