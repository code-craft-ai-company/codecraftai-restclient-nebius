"""
    .. module:: nebiustaskhandle
        :platform: Darwin, Linux, Unix, Windows
        :synopsis: Module that contains the :class:`NebiusTaskHandle` class
                   used to poll Nebius long-running operations.

    .. moduleauthor:: Myron Walker <myron.walker@gmail.com>
"""

__author__ = "Myron Walker"
__copyright__ = "Copyright 2026, Code Craft AI LLC"
__credits__ = []


from typing import Any, Optional

import time

from ccai.errors.exceptions import SemanticError

from ccai.interfaces.itaskhandle import TaskResult, TaskState

from ccai.restclient.nebius.aspectsnebius import AspectsNebius
from ccai.restclient.nebius.model.nebiusoperationresult import (
    NebiusOperationResult
)


# Terminal operation status strings reported by the Nebius operations API.
_TERMINAL_STATUSES = frozenset({"DONE", "FAILED", "CANCELLED"})

# Map the terminal Nebius operation statuses onto the neutral TaskState enum.
_TASK_STATE_BY_STATUS = {
    "DONE": TaskState.SUCCEEDED,
    "FAILED": TaskState.FAILED,
    "CANCELLED": TaskState.CANCELLED,
}


class NebiusTaskHandle:
    """
        :class:`NebiusTaskHandle` is the typed handle returned for every
        async Nebius operation.  It implements ``ITaskHandle`` —
        :meth:`wait` polls the operations endpoint per the supplied
        :class:`AspectsNebius` until a terminal state is reached or the
        completion budget is exhausted, and returns a neutral
        :class:`TaskResult`.  The raw :class:`NebiusOperationResult` that
        was observed last stays available as :attr:`last_result`.

        The handle holds a back-reference to the owning client so it can
        re-issue the operation-status GET; no behaviour-modifying decorators
        are used.

        A handle constructed with a terminal ``result`` (for example for a
        resource that already existed, so there is no operation to poll) is
        complete from the start: :meth:`wait` returns the
        :class:`TaskResult` of that result without any request.
    """

    def __init__(self, *, operation_id: str, client: Any,
                 result: Optional[NebiusOperationResult] = None) -> None:
        """
            Initialize a Nebius task handle.

            :param operation_id: The Nebius operation identifier to poll.
            :param client: The owning :class:`NebiusClient` instance.
            :param result: Optional already-known result; when its status is
                terminal the handle is complete and never polls.

            :returns: ``None``.

            :raises: :class:`SemanticError` when ``operation_id`` is empty.
        """
        if operation_id is None or len(operation_id) == 0:
            raise SemanticError(
                "NebiusTaskHandle requires a non-empty 'operation_id'."
            )

        self._operation_id = operation_id
        self._client = client
        self._last_result: Optional[NebiusOperationResult] = result
        return

    @property
    def operation_id(self) -> str:
        """
            The Nebius operation identifier this handle polls.

            :returns: The operation identifier string.
        """
        rtnval = self._operation_id
        return rtnval

    @property
    def last_result(self) -> Optional[NebiusOperationResult]:
        """
            The raw operation record most recently observed for this handle,
            as returned by the operations endpoint (or as given to the
            constructor).  Carries the Nebius ``status``, ``error``,
            ``resource_id`` and ``metadata`` that the neutral
            :class:`TaskResult` returned by :meth:`wait` summarises.

            :returns: The last :class:`NebiusOperationResult`, or ``None``
                when the operation has not been polled yet.
        """
        rtnval = self._last_result
        return rtnval

    def task_id(self) -> str:
        """
            Return the vendor task identifier.

            :returns: The operation identifier string.
        """
        rtnval = self._operation_id
        return rtnval

    def is_done(self) -> bool:
        """
            Return whether the most recently observed status is terminal.

            Does not poll the network.

            :returns: ``True`` when the last observed status is terminal.
        """
        rtnval = False
        if self._last_result is not None:
            if self._last_result.status in _TERMINAL_STATUSES:
                rtnval = True
        return rtnval

    def cancel(self, *, aspects: Optional[AspectsNebius] = None) -> None:
        """
            Request cancellation of the operation.

            A no-op once the operation has reached a terminal state.  This
            client does not implement operation cancellation against the
            Nebius API, so cancelling a running operation is unsupported.

            :param aspects: Behaviour control for the call.

            :returns: ``None``.

            :raises: ``NotImplementedError`` when the operation is not known
                to be terminal.
        """
        if self.is_done():
            return None

        err_msg = (
            "NebiusTaskHandle.cancel is not supported: this client does not "
            "implement Nebius operation cancellation (operation {0!r})."
        ).format(self._operation_id)
        raise NotImplementedError(err_msg)

    def poll_once(self, *,
                  aspects: Optional[AspectsNebius] = None
                  ) -> NebiusOperationResult:
        """
            Issue a single operation-status GET and return the result.

            :param aspects: Behaviour control for the call; ``None`` uses the
                client's aspects.

            :returns: A :class:`NebiusOperationResult`.
        """
        result = self._client.get_operation(operation_id=self._operation_id,
                                             aspects=aspects)
        self._last_result = result
        return result

    def wait(self, *, aspects: Optional[AspectsNebius] = None
             ) -> TaskResult:
        """
            Poll the operations endpoint until the operation reaches a
            terminal state or the completion budget is exhausted.

            A handle whose last observed status is already terminal returns
            the result of that status without polling.

            A poll that fails with a connection failure the caller's aspects
            accept (see :meth:`AspectsRest.allows_connection_exception`)
            counts as a missed poll and is repeated at the next interval;
            every other exception propagates.  The default aspects accept
            only failures before the poll request was delivered.

            :param aspects: Behaviour control supplying the polling interval
                and completion timeout; ``None`` uses the client's aspects.

            :returns: A :class:`TaskResult` whose ``state`` is
                ``SUCCEEDED``, ``FAILED`` or ``CANCELLED``.  The raw
                :class:`NebiusOperationResult` it was built from is
                :attr:`last_result`.

            :raises: :class:`SemanticError` when the aspects supply a
                non-positive interval or timeout; :class:`TimeoutError`
                when the budget is exhausted.
        """
        if self.is_done():
            rtnval = self._to_task_result(result=self._last_result)
            return rtnval

        if aspects is None:
            aspects = self._client.aspects

        interval = aspects.completion_interval
        timeout = aspects.completion_timeout

        if interval <= 0:
            raise SemanticError(
                "NebiusTaskHandle.wait requires completion_interval > 0."
            )
        if timeout <= 0:
            raise SemanticError(
                "NebiusTaskHandle.wait requires completion_timeout > 0."
            )

        start = time.monotonic()
        deadline = start + timeout

        rtnval: Optional[TaskResult] = None
        while True:
            poll_failure: Optional[BaseException] = None
            try:
                result = self.poll_once(aspects=aspects)
            except Exception as xcpt:
                # Only the connection failures the caller's aspects allow are
                # treated as a missed poll; everything else propagates.
                if not aspects.allows_connection_exception(xcpt):
                    raise
                poll_failure = xcpt
            else:
                if result.status in _TERMINAL_STATUSES:
                    rtnval = self._to_task_result(result=result)
                    break

            now = time.monotonic()
            if now >= deadline:
                last_status = None
                if self._last_result is not None:
                    last_status = self._last_result.status
                err_msg = (
                    "NebiusTaskHandle.wait timed out after {0}s for "
                    "operation {1!r} (last status {2!r})."
                ).format(timeout, self._operation_id, last_status)
                raise TimeoutError(err_msg) from poll_failure

            time.sleep(interval)

        return rtnval

    def _to_task_result(self, *, result: NebiusOperationResult) -> TaskResult:
        """
            Adapt a terminal :class:`NebiusOperationResult` into a neutral
            :class:`TaskResult`.

            :param result: The operation record to adapt.

            :returns: A :class:`TaskResult` carrying the mapped state, the
                error text of a failed operation, and the identifier of the
                affected resource (when the operation named one) as
                ``payload["resource_id"]``.
        """
        state = _TASK_STATE_BY_STATUS.get(result.status, TaskState.RUNNING)

        error_value = None
        if state == TaskState.FAILED:
            error_value = result.error

        payload = None
        if result.resource_id is not None:
            payload = {"resource_id": result.resource_id}

        rtnval = TaskResult(task_id=self._operation_id, state=state,
                            error=error_value, payload=payload)
        return rtnval
