"""
    .. module:: nebiuswire
        :platform: Darwin, Linux, Unix, Windows
        :synopsis: Module that contains helpers for the JSON shape of the
                   Nebius AI Cloud REST API: resource envelopes, operations
                   and int64 values.

    Every Nebius resource travels as ``{"metadata": ..., "spec": ...,
    "status": ...}`` where ``metadata`` is ``nebius.common.v1.ResourceMetadata``
    (``id``, ``parentId``, ``name``, ``labels``, ``resourceVersion``,
    ``createdAt``, ``updatedAt``).  JSON names are lowerCamelCase and int64
    values are strings (proto3 JSON mapping, as served by
    ``https://api.nebius.cloud/openapi.json``).  Every Create, Update and Delete
    answers with a ``nebius.common.v1.Operation``
    (``nebius/common/v1/operation.proto`` in github.com/nebius/api).

    .. moduleauthor:: Myron Walker <myron.walker@gmail.com>
"""

__author__ = "Myron Walker"
__copyright__ = "Copyright 2026, Code Craft AI LLC"
__credits__ = []


import copy

from typing import Any, Dict, List, Optional, Tuple

from ccai.restclient.nebius.exceptions.nebiusexceptions import NebiusApiError


# Name of the header that lists the fields an Update resets to their default
# value (nebius/api README, "Method Update and X-ResetMask Header").
RESET_MASK_HEADER = "X-ResetMask"

# Name of the header that makes a modifying call safe to repeat (nebius/api
# README, "Idempotency").
IDEMPOTENCY_KEY_HEADER = "X-Idempotency-Key"

# The fields of a list response (e.g. nebius.vpc.v1.ListNetworksResponse).
PAGE_ITEMS_FIELD = "items"
PAGE_CURSOR_FIELD = "nextPageToken"

# The query parameters of a list request (e.g. GET /vpc/v1/networks).
PAGE_SIZE_PARAM = "pageSize"
PAGE_TOKEN_PARAM = "pageToken"

# google.rpc.Code values an Operation can finish with
# (nebius/common/v1/operation.proto, Operation.status).
GRPC_CODE_OK = 0
GRPC_CODE_CANCELLED = 1
GRPC_CODE_NOT_FOUND = 5

# Names of the canonical gRPC status codes, for error messages.
GRPC_CODE_NAMES = {
    0: "OK",
    1: "CANCELLED",
    2: "UNKNOWN",
    3: "INVALID_ARGUMENT",
    4: "DEADLINE_EXCEEDED",
    5: "NOT_FOUND",
    6: "ALREADY_EXISTS",
    7: "PERMISSION_DENIED",
    8: "RESOURCE_EXHAUSTED",
    9: "FAILED_PRECONDITION",
    10: "ABORTED",
    11: "OUT_OF_RANGE",
    12: "UNIMPLEMENTED",
    13: "INTERNAL",
    14: "UNAVAILABLE",
    15: "DATA_LOSS",
    16: "UNAUTHENTICATED",
}


def section_of(*, resource: Any, name: str) -> Dict[str, Any]:
    """
        Return one section (``metadata``, ``spec`` or ``status``) of a Nebius
        resource, or an empty dict when it is absent.

        :param resource: The resource JSON object.
        :param name: The section name.

        :returns: The section dict (never ``None``).
    """
    section = None
    if isinstance(resource, dict):
        section = resource.get(name, None)
    if not isinstance(section, dict):
        section = {}
    rtnval = section
    return rtnval


def resource_id_of(*, resource: Any) -> str:
    """
        Return ``metadata.id`` of a Nebius resource.

        :param resource: The resource JSON object.

        :returns: The resource identifier.

        :raises: :class:`NebiusApiError` when the resource carries no id.
    """
    metadata = section_of(resource=resource, name="metadata")
    resource_id = metadata.get("id", None)
    if not isinstance(resource_id, str) or len(resource_id) == 0:
        raise NebiusApiError(
            "Nebius resource carries no 'metadata.id'."
        )
    rtnval = resource_id
    return rtnval


def int64_of(*, value: Any) -> Optional[int]:
    """
        Convert an int64 JSON value (a decimal string, or a number) to int.

        :param value: The JSON value.

        :returns: The integer, or ``None`` when the value is absent or not a
            decimal integer.
    """
    rtnval: Optional[int] = None
    if isinstance(value, bool):
        return rtnval
    if isinstance(value, int):
        rtnval = value
    elif isinstance(value, str):
        stripped = value.strip()
        if stripped.isdigit():
            rtnval = int(stripped)
    return rtnval


def new_metadata(*, parent_id: str, name: str,
                 labels: Optional[Dict[str, str]]) -> Dict[str, Any]:
    """
        Build the ``metadata`` of a Create request.

        :param parent_id: The parent (project, or security group for a rule).
        :param name: The resource name.
        :param labels: Optional labels.

        :returns: A ``ResourceMetadata`` JSON object.
    """
    metadata: Dict[str, Any] = {"parentId": parent_id, "name": name}
    if labels is not None:
        metadata["labels"] = dict(labels)
    rtnval = metadata
    return rtnval


def update_body_of(*, resource: Dict[str, Any],
                   spec_changes: Optional[Dict[str, Any]] = None,
                   labels: Optional[Dict[str, str]] = None
                   ) -> Dict[str, Any]:
    """
        Build a minimal Update body for a resource just read with Get.

        The service changes a field only when the request carries a
        non-default value for it or the field is in ``X-ResetMask`` (nebius/api
        README, "Method Update and X-ResetMask Header"), so the body carries
        only what changes: ``metadata`` with ``id``, the required
        ``parentId`` (common/v1/metadata.proto) and the ``resourceVersion``
        read (an update against a newer version is rejected), plus the changed
        top-level ``spec`` fields and/or ``labels``.  Nothing else is echoed
        back: never ``status``, and never a spec field the caller did not
        change (for an instance this keeps the sensitive
        ``cloudInitUserData`` out of every update).

        :param resource: The resource as returned by Get.
        :param spec_changes: Top-level spec fields to send, with their new
            values (lists are sent whole: lists are updated element by
            element, README "Lists and Maps").
        :param labels: New ``metadata.labels``, or ``None`` to leave them.

        :returns: A new ``{"metadata": ..., "spec": ...}`` dict.
    """
    read_metadata = section_of(resource=resource, name="metadata")
    metadata: Dict[str, Any] = {}
    for field_name in ("id", "parentId", "resourceVersion"):
        if read_metadata.get(field_name, None) is not None:
            metadata[field_name] = read_metadata[field_name]
    if labels is not None:
        metadata["labels"] = dict(labels)
    rtnval: Dict[str, Any] = {"metadata": metadata}
    if spec_changes is not None and len(spec_changes) > 0:
        rtnval["spec"] = copy.deepcopy(spec_changes)
    return rtnval


def parse_operation(*, payload: Any) -> Tuple[str, Optional[str]]:
    """
        Read the operation and resource identifiers from an Operation.

        :param payload: The ``nebius.common.v1.Operation`` JSON object a
            Create, Update or Delete answered with.

        :returns: A tuple of the operation id and the ``resourceId`` (``None``
            when empty).

        :raises: :class:`NebiusApiError` when the payload is not an operation
            with an id.
    """
    op_id = None
    resource_id = None
    if isinstance(payload, dict):
        op_id = payload.get("id", None)
        resource_id = payload.get("resourceId", None)

    if not isinstance(op_id, str) or len(op_id) == 0:
        raise NebiusApiError(
            "Nebius async response did not carry an operation id."
        )
    if not isinstance(resource_id, str) or len(resource_id) == 0:
        resource_id = None

    rtnval = (op_id, resource_id)
    return rtnval


def operation_outcome(*, payload: Dict[str, Any]
                      ) -> Tuple[str, Optional[str], Optional[int]]:
    """
        Classify an Operation into ``RUNNING``, ``DONE``, ``FAILED`` or
        ``CANCELLED``.

        nebius/api README ("Operations", "Status"): "An operation is considered
        complete when its ``status`` field is set.  If the ``status`` field is
        ``null``, the operation is still in progress."  ``status.code`` 0 is
        success; any other code means failed or cancelled
        (nebius/common/v1/operation.proto).  An absent ``code`` is 0 (JSON
        omits default values); a ``code`` that is present but not an integer
        is treated as a failure, never as success.

        :param payload: The Operation JSON object.

        :returns: A tuple of the status string, the error text (``None``
            unless failed or cancelled) and the gRPC code (``None`` while
            running or when the code was unreadable).
    """
    status = payload.get("status", None)

    if not isinstance(status, dict):
        rtnval = ("RUNNING", None, None)
        return rtnval

    message = status.get("message", "")
    raw_code = status.get("code", None)
    if raw_code is None:
        code: Optional[int] = GRPC_CODE_OK
    elif isinstance(raw_code, bool):
        code = None
    elif isinstance(raw_code, int):
        code = raw_code
    else:
        code = int64_of(value=raw_code)

    if code is None:
        error_text = "UNREADABLE status code {!r}: {}".format(raw_code,
                                                             message)
        rtnval = ("FAILED", error_text, None)
        return rtnval

    if code == GRPC_CODE_OK:
        rtnval = ("DONE", None, GRPC_CODE_OK)
        return rtnval

    error_text = "{} ({}): {}".format(GRPC_CODE_NAMES.get(code, "CODE"), code,
                                      message)
    if code == GRPC_CODE_CANCELLED:
        rtnval = ("CANCELLED", error_text, code)
    else:
        rtnval = ("FAILED", error_text, code)
    return rtnval


def id_list_of(*, entries: Any) -> List[str]:
    """
        Collect the ``id`` of each ``{"id": ...}`` entry of a list.

        :param entries: A JSON list of objects carrying ``id``.

        :returns: The identifiers, order kept; entries without an id skipped.
    """
    out: List[str] = []
    if isinstance(entries, list):
        for entry in entries:
            if isinstance(entry, dict):
                entry_id = entry.get("id", None)
                if isinstance(entry_id, str) and len(entry_id) > 0:
                    out.append(entry_id)
    rtnval = out
    return rtnval
