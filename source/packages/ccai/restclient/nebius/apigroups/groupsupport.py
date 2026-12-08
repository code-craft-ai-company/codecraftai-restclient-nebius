"""
    .. module:: groupsupport
        :platform: Darwin, Linux, Unix, Windows
        :synopsis: Module that contains shared helpers for the Nebius api
                   groups — HTTP status reclassification, cursor paging,
                   Get/List/Delete calls and long-running operations.

    .. moduleauthor:: Myron Walker <myron.walker@gmail.com>
"""

__author__ = "Myron Walker"
__copyright__ = "Copyright 2026, Code Craft AI LLC"
__credits__ = []


import json
import os

from typing import Any, Callable, Dict, Iterator, List, Optional

from requests import Response

from ccai.restclient.nebius.aspectsnebius import AspectsNebius
from ccai.restclient.nebius.exceptions.nebiusexceptions import (
    NebiusApiError, NebiusAuthenticationError
)
from ccai.restclient.nebius.model.nebiusoperationresult import (
    NebiusOperationResult
)
from ccai.restclient.nebius.model.nebiustaskhandle import NebiusTaskHandle
from ccai.restclient.nebius.nebiusurl import compose_leaf
from ccai.restclient.nebius.nebiuswire import (
    GRPC_CODE_NOT_FOUND, PAGE_CURSOR_FIELD, PAGE_ITEMS_FIELD, PAGE_SIZE_PARAM,
    PAGE_TOKEN_PARAM, parse_operation
)


def _grpc_code_of(*, text: Any) -> Optional[int]:
    """
        Read the gRPC status code from a Nebius error body
        ``{"code": <int>, "message": <str>}``
        (https://docs.nebius.com/rest-api/errors).

        :param text: The response body text.

        :returns: The code, or ``None`` when the body is not such an object.
    """
    rtnval: Optional[int] = None
    if not isinstance(text, str) or len(text) == 0:
        return rtnval
    try:
        payload = json.loads(text)
    except ValueError:
        return rtnval
    if isinstance(payload, dict):
        code = payload.get("code", None)
        if isinstance(code, int) and not isinstance(code, bool):
            rtnval = code
    return rtnval


def raise_for_status(*, response: Response, action: str) -> None:
    """
        Reclassify a non-success Nebius HTTP response into a typed error.

        A 2xx is a no-op.  401/403 reclassify into
        :class:`NebiusAuthenticationError`.  Any other non-2xx code raises
        a :class:`NebiusApiError` carrying the status, the response body and
        the gRPC ``code`` of the Nebius error body when present.

        :param response: The :class:`Response` to inspect.
        :param action: Short description of the attempted action, used in
            the error message.

        :returns: ``None``.

        :raises: :class:`NebiusAuthenticationError`, :class:`NebiusApiError`.
    """
    status = response.status_code
    if 200 <= status < 300:
        return

    if status in (401, 403):
        err_msg_lines = ["Nebius rejected an authenticated request."]
        err_msg_lines.append("ACTION: {}".format(action))
        err_msg_lines.append("STATUS: {}".format(status))
        err_msg_lines.append("RESPONSE:")
        err_msg_lines.append(response.text)
        err_msg = os.linesep.join(err_msg_lines)
        raise NebiusAuthenticationError(err_msg)

    err_msg_lines = ["Nebius API call failed."]
    err_msg_lines.append("ACTION: {}".format(action))
    err_msg_lines.append("STATUS: {}".format(status))
    err_msg_lines.append("RESPONSE:")
    err_msg_lines.append(response.text)
    err_msg = os.linesep.join(err_msg_lines)
    raise NebiusApiError(err_msg, status=status, body=response.text,
                         code=_grpc_code_of(text=response.text))


def is_not_found(*, response: Response) -> bool:
    """
        Return whether a response indicates a missing resource.

        :param response: The :class:`Response` to inspect.

        :returns: ``True`` when the status code is 404 (gRPC ``NOT_FOUND``,
            https://docs.nebius.com/rest-api/errors) and the error body
            carries code 5 or no code.  A 404 with another code (for example a
            gateway's unknown-route answer) is not treated as "absent", so it
            is raised as an error instead of being skipped.
    """
    rtnval = False
    if response.status_code == 404:
        body_code = _grpc_code_of(text=getattr(response, "text", ""))
        rtnval = body_code is None or body_code == GRPC_CODE_NOT_FOUND
    return rtnval


def iter_pages(*, fetch_page: Callable[[Optional[str]], Dict[str, Any]],
               items_field: str = "items",
               cursor_field: str = "next_page_token") -> Iterator[Dict[str, Any]]:
    """
        Traverse a cursor-paginated Nebius list endpoint.

        :param fetch_page: Callable accepting the current page token
            (``None`` on the first call) and returning a page dict.
        :param items_field: Name of the field holding the item list.
        :param cursor_field: Name of the field holding the next page token;
            an empty or absent value terminates traversal.

        :returns: An iterator over the items across every page.

        :raises: :class:`NebiusApiError` when a page omits the items field
            or when the endpoint returns a cursor token that has already
            been seen (cursor cycle).  Both are conditions of the remote
            service, not misuse of this API.
    """
    cursor: Optional[str] = None
    seen_cursors: List[str] = []
    while True:
        page = fetch_page(cursor)
        if items_field not in page:
            err_msg_lines = ["Nebius list page missing the items field."]
            err_msg_lines.append("FIELD: {}".format(items_field))
            err_msg = os.linesep.join(err_msg_lines)
            raise NebiusApiError(err_msg)

        items = page[items_field]
        if items is None:
            items = []
        for item in items:
            yield item

        next_cursor = page.get(cursor_field, None)
        if next_cursor is None or len(next_cursor) == 0:
            break

        if next_cursor in seen_cursors:
            err_msg_lines = ["Nebius cursor pagination detected a cursor cycle."]
            err_msg_lines.append("REPEATED CURSOR: {}".format(next_cursor))
            err_msg = os.linesep.join(err_msg_lines)
            raise NebiusApiError(err_msg)

        seen_cursors.append(next_cursor)
        cursor = next_cursor
    return


def collect_pages(*, fetch_page: Callable[[Optional[str]], Dict[str, Any]],
                  items_field: str = "items",
                  cursor_field: str = "next_page_token"
                  ) -> List[Dict[str, Any]]:
    """
        Collect every item from a cursor-paginated Nebius list endpoint.

        :param fetch_page: Callable accepting the current page token.
        :param items_field: Name of the field holding the item list.
        :param cursor_field: Name of the field holding the next page token.

        :returns: A list of all item dicts across every page.
    """
    out: List[Dict[str, Any]] = []
    for item in iter_pages(fetch_page=fetch_page, items_field=items_field,
                           cursor_field=cursor_field):
        out.append(item)
    rtnval = out
    return rtnval


def list_resources(*, client: Any, leaf: str, params: Dict[str, str],
                   aspects: Optional[AspectsNebius],
                   action: str) -> List[Dict[str, Any]]:
    """
        Collect every resource of a Nebius List call (e.g.
        ``GET /vpc/v1/networks?parentId=...``), following ``nextPageToken``.

        The page size comes from ``aspects.page_size`` (sent as ``pageSize``).
        A page that omits ``items`` is an empty page: the proto3 JSON mapping
        leaves out empty repeated fields (https://protobuf.dev/programming-guides/json/).
        A page that is not a JSON object raises :class:`NebiusApiError`.

        :param client: The owning :class:`NebiusClient`.
        :param leaf: The list path.
        :param params: The filter query parameters (e.g. ``parentId``).
        :param aspects: Behaviour control; ``None`` uses the client's aspects.
        :param action: Description of the call, for error messages.

        :returns: The raw resource dicts across every page.
    """
    aspects = client.resolve_aspects(aspects=aspects)

    def _fetch(cursor: Optional[str]) -> Dict[str, Any]:
        page_params: Dict[str, str] = dict(params)
        page_params[PAGE_SIZE_PARAM] = str(aspects.page_size)
        if cursor is not None:
            page_params[PAGE_TOKEN_PARAM] = cursor
        response = client.request(method="GET", leaf=leaf,
                                  params=page_params, aspects=aspects)
        raise_for_status(response=response, action=action)
        page = response.json()
        if not isinstance(page, dict):
            raise NebiusApiError(
                "Nebius list page is not a JSON object ({}).".format(action)
            )
        if PAGE_ITEMS_FIELD not in page:
            page[PAGE_ITEMS_FIELD] = []
        rtnval = page
        return rtnval

    rtnval = collect_pages(fetch_page=_fetch, items_field=PAGE_ITEMS_FIELD,
                           cursor_field=PAGE_CURSOR_FIELD)
    return rtnval


def get_resource(*, client: Any, collection_leaf: str, resource_id: str,
                 aspects: Optional[AspectsNebius],
                 action: str) -> Optional[Dict[str, Any]]:
    """
        Read one resource with ``GET <collection>/{id}``.

        :param client: The owning :class:`NebiusClient`.
        :param collection_leaf: The collection path (e.g.
            ``/compute/v1/instances``).
        :param resource_id: The resource identifier.
        :param aspects: Behaviour control; ``None`` uses the client's aspects.
        :param action: Description of the call, for error messages.

        :returns: The resource dict, or ``None`` when the service answers
            404 (``NOT_FOUND``).
    """
    leaf = compose_leaf(parts=collection_leaf.strip("/").split("/")
                        + [resource_id])
    response = client.request(method="GET", leaf=leaf, aspects=aspects)
    if is_not_found(response=response):
        rtnval: Optional[Dict[str, Any]] = None
        return rtnval
    raise_for_status(response=response, action=action)
    payload = response.json()
    if not isinstance(payload, dict):
        raise NebiusApiError(
            "Nebius resource is not a JSON object ({}).".format(action)
        )
    rtnval = payload
    return rtnval


def get_resource_by_name(*, client: Any, collection_leaf: str,
                         parent_id: str, name: str,
                         aspects: Optional[AspectsNebius],
                         action: str) -> Optional[Dict[str, Any]]:
    """
        Read one resource with
        ``GET <collection>/get-by-name?parentId=...&name=...``.

        :param client: The owning :class:`NebiusClient`.
        :param collection_leaf: The collection path.
        :param parent_id: The parent identifier.
        :param name: The resource name.
        :param aspects: Behaviour control; ``None`` uses the client's aspects.
        :param action: Description of the call, for error messages.

        :returns: The resource dict, or ``None`` on 404.
    """
    leaf = collection_leaf + "/get-by-name"
    params = {"parentId": parent_id, "name": name}
    response = client.request(method="GET", leaf=leaf, params=params,
                              aspects=aspects)
    if is_not_found(response=response):
        rtnval: Optional[Dict[str, Any]] = None
        return rtnval
    raise_for_status(response=response, action=action)
    payload = response.json()
    if not isinstance(payload, dict):
        raise NebiusApiError(
            "Nebius resource is not a JSON object ({}).".format(action)
        )
    rtnval = payload
    return rtnval


def start_operation(*, client: Any, method: str, leaf: str,
                    json_body: Optional[Dict[str, Any]],
                    operations_leaf: str,
                    aspects: Optional[AspectsNebius], action: str,
                    headers: Optional[Dict[str, str]] = None
                    ) -> NebiusTaskHandle:
    """
        Issue a modifying call that answers with a
        ``nebius.common.v1.Operation`` and return a handle for it.

        :param client: The owning :class:`NebiusClient`.
        :param method: ``POST``, ``PATCH`` or ``DELETE``.
        :param leaf: The request path.
        :param json_body: The request body, or ``None``.
        :param operations_leaf: The path operations of this resource
            collection are read from (e.g.
            ``/compute/v1/instances/operations``).
        :param aspects: Behaviour control; ``None`` uses the client's aspects.
        :param action: Description of the call, for error messages.
        :param headers: Optional extra headers (e.g. ``X-ResetMask``).

        :returns: A :class:`NebiusTaskHandle`; its ``resource_id`` is the
            operation's ``resourceId``.

        :raises: :class:`NebiusApiError` on a non-2xx answer or an answer
            that is not an operation.
    """
    response = client.request(method=method, leaf=leaf, json_body=json_body,
                              headers=headers, aspects=aspects)
    raise_for_status(response=response, action=action)
    op_id, resource_id = parse_operation(payload=response.json())
    rtnval = NebiusTaskHandle(operation_id=op_id, client=client,
                              operations_leaf=operations_leaf,
                              resource_id=resource_id)
    return rtnval


def wait_for_success(*, handle: NebiusTaskHandle,
                     aspects: Optional[AspectsNebius],
                     action: str) -> NebiusOperationResult:
    """
        Wait for an operation and require it to succeed.

        The polling interval and budget come from the aspects
        (``completion_interval``/``completion_timeout``).

        :param handle: The handle to wait on.
        :param aspects: Behaviour control; ``None`` uses the client's aspects.
        :param action: Description of the operation, for error messages.

        :returns: The terminal :class:`NebiusOperationResult`.

        :raises: :class:`NebiusApiError` when the operation failed or was
            cancelled; :class:`TimeoutError` when the budget runs out.
    """
    handle.wait(aspects=aspects)
    result = handle.last_result
    if result is None or result.status != "DONE":
        status = None
        error = None
        code = None
        if result is not None:
            status = result.status
            error = result.error
            code = result.code
        err_msg_lines = ["Nebius operation did not succeed."]
        err_msg_lines.append("ACTION: {}".format(action))
        err_msg_lines.append("OPERATION: {}".format(handle.operation_id))
        err_msg_lines.append("STATUS: {}".format(status))
        err_msg_lines.append("ERROR: {}".format(error))
        err_msg = os.linesep.join(err_msg_lines)
        raise NebiusApiError(err_msg, code=code)
    rtnval = result
    return rtnval


def created_resource_id(*, handle: NebiusTaskHandle,
                        aspects: Optional[AspectsNebius], action: str) -> str:
    """
        Return the id of the resource a create operation makes.

        The operation's ``resourceId`` is normally present in the first
        answer.  When it is not, the operation is waited on and the id is
        read from the finished operation, so a created resource is never
        left behind unnamed.

        :param handle: The create operation's handle.
        :param aspects: Behaviour control for the wait; ``None`` uses the
            client's aspects.
        :param action: Description of the operation, for error messages.

        :returns: The resource id.

        :raises: :class:`NebiusApiError` when the operation fails or names no
            resource even when finished; :class:`TimeoutError` when the wait
            budget runs out.
    """
    resource_id = handle.resource_id
    if resource_id is None or len(resource_id) == 0:
        wait_for_success(handle=handle, aspects=aspects, action=action)
        resource_id = handle.resource_id
    if resource_id is None or len(resource_id) == 0:
        err_msg_lines = [
            "Nebius operation finished without naming the resource it made."
        ]
        err_msg_lines.append("ACTION: {}".format(action))
        err_msg_lines.append("OPERATION: {}".format(handle.operation_id))
        err_msg = os.linesep.join(err_msg_lines)
        raise NebiusApiError(err_msg)
    rtnval = resource_id
    return rtnval


def delete_resource(*, client: Any, collection_leaf: str, resource_id: str,
                    aspects: Optional[AspectsNebius],
                    action: str) -> Optional[NebiusTaskHandle]:
    """
        Delete a resource with ``DELETE <collection>/{id}`` and wait for the
        deletion to finish.  A 404 means already removed.

        Waiting matters: Nebius refuses to delete a network that still has
        subnets or a security group a NIC still uses, so a caller that tears
        down in order must see each deletion complete.

        :param client: The owning :class:`NebiusClient`.
        :param collection_leaf: The collection path.
        :param resource_id: The resource identifier.
        :param aspects: Behaviour control; ``None`` uses the client's aspects.
        :param action: Description of the call, for error messages.

        :returns: The completed handle, or ``None`` when the resource was
            already absent.
    """
    leaf = compose_leaf(parts=collection_leaf.strip("/").split("/")
                        + [resource_id])
    response = client.request(method="DELETE", leaf=leaf, aspects=aspects)
    if is_not_found(response=response):
        rtnval: Optional[NebiusTaskHandle] = None
        return rtnval
    raise_for_status(response=response, action=action)
    op_id, op_resource_id = parse_operation(payload=response.json())
    handle = NebiusTaskHandle(operation_id=op_id, client=client,
                              operations_leaf=collection_leaf + "/operations",
                              resource_id=op_resource_id)
    wait_for_success(handle=handle, aspects=aspects, action=action)
    rtnval = handle
    return rtnval
