"""
    .. module:: operationsgroup
        :platform: Darwin, Linux, Unix, Windows
        :synopsis: Module that contains the :class:`OperationsGroup` api
                   group exposing the Nebius long-running operations
                   endpoint.

    .. moduleauthor:: Myron Walker <myron.walker@gmail.com>
"""

__author__ = "Myron Walker"
__copyright__ = "Copyright 2026, Code Craft AI LLC"
__credits__ = []


from typing import Any, Dict, Optional

from ccai.errors.exceptions import SemanticError

from ccai.restclient.base.restapigroup import RestApiGroup

from ccai.restclient.nebius.aspectsnebius import (
    AspectsNebius
)
from ccai.restclient.nebius.nebiusurl import compose_leaf
from ccai.restclient.nebius.nebiuswire import operation_outcome
from ccai.restclient.nebius.apigroups.groupsupport import raise_for_status
from ccai.restclient.nebius.model.nebiusoperationresult import (
    NebiusOperationResult
)


# Operation fields kept in NebiusOperationResult.metadata for diagnostics.
_DIAGNOSTIC_FIELDS = ("description", "createdAt", "createdBy", "finishedAt")


class OperationsGroup(RestApiGroup):
    """
        :class:`OperationsGroup` reads Nebius long-running operations
        (``nebius.common.v1.Operation``).  Every Create, Update and Delete
        answers with an operation; :class:`NebiusTaskHandle` polls this group
        to observe completion.

        Nebius serves ``OperationService.Get`` per service and resource
        collection: ``GET /<group>/<version>/<collection>/operations/{id}``
        (for example ``/compute/v1/instances/operations/{id}``; see
        https://api.nebius.cloud/openapi.json).  The nebius/api README:
        "use the same endpoint as the service that initiated the operation".
    """

    BASE_LEAF = ""

    def get(self, *, operation_id: str,
            operations_leaf: Optional[str] = None,
            aspects: Optional[AspectsNebius] = None
            ) -> NebiusOperationResult:
        """
            Fetch the current status of a long-running operation.

            The operation is complete when its ``status`` is set; success is
            ``status.code == 0`` (nebius/api README, "Operations").  The state
            is normalised into the ``RUNNING/DONE/FAILED/CANCELLED`` set
            carried by :class:`NebiusOperationResult`.

            :param operation_id: The Nebius operation identifier.
            :param operations_leaf: The operations path of the collection
                that started the operation, e.g.
                ``/compute/v1/instances/operations``.
            :param aspects: Behaviour control for the call; ``None`` uses
                the client's aspects.

            :returns: A :class:`NebiusOperationResult`.

            :raises: :class:`SemanticError` when ``operation_id`` is empty;
                ``ValueError`` when ``operations_leaf`` is not given (Nebius
                has no global operations path; a handle built without one
                cannot be polled).
        """
        if operation_id is None or len(operation_id) == 0:
            raise SemanticError(
                "'operation_id' must be a non-empty string."
            )
        if operations_leaf is None or len(operations_leaf) == 0:
            raise ValueError(
                "Nebius serves operations per resource collection (e.g. "
                "/compute/v1/instances/operations); 'operations_leaf' is "
                "required to read operation {!r}.".format(operation_id)
            )

        client = self.client
        leaf = compose_leaf(parts=operations_leaf.strip("/").split("/")
                            + [operation_id])
        response = client.request(method="GET", leaf=leaf, aspects=aspects)
        raise_for_status(response=response, action="get operation")

        payload = response.json()
        if not isinstance(payload, dict):
            payload = {}
        normalised = self._normalise(payload=payload,
                                     operation_id=operation_id)
        rtnval = normalised
        return rtnval

    @staticmethod
    def _normalise(*, payload: Dict[str, Any],
                   operation_id: str) -> NebiusOperationResult:
        """
            Normalise a raw Operation payload into a NebiusOperationResult.

            :param payload: The raw ``nebius.common.v1.Operation`` JSON.
            :param operation_id: The operation identifier.

            :returns: A normalised :class:`NebiusOperationResult`.
        """
        status, error_text, code = operation_outcome(payload=payload)

        resource_id = payload.get("resourceId", None)
        if not isinstance(resource_id, str) or len(resource_id) == 0:
            resource_id = None

        metadata: Dict[str, Any] = {}
        for field_name in _DIAGNOSTIC_FIELDS:
            if field_name in payload:
                metadata[field_name] = payload[field_name]

        op_id = payload.get("id", None)
        if not isinstance(op_id, str) or len(op_id) == 0:
            op_id = operation_id

        rtnval = NebiusOperationResult(
            id=op_id,
            done=(status in ("DONE", "FAILED", "CANCELLED")),
            status=status,
            error=error_text,
            code=code,
            resource_id=resource_id,
            metadata=metadata if len(metadata) > 0 else None,
        )
        return rtnval
