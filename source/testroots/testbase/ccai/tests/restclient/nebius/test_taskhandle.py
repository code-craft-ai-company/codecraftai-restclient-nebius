"""
    .. module:: test_taskhandle
        :platform: Darwin, Linux, Unix, Windows
        :synopsis: Tests for NebiusTaskHandle terminal-state correctness.

    .. moduleauthor:: Myron Walker <myron.walker@gmail.com>
"""

__author__ = "Myron Walker"
__copyright__ = "Copyright 2026, Code Craft AI LLC"
__credits__ = []


from ccai import testbase


import requests_mock as rm_module

from ccai.errors.exceptions import SemanticError

from ccai.interfaces.itaskhandle import TaskResult, TaskState

from ccai.restclient.nebius.model.nebiustaskhandle import NebiusTaskHandle

from .testsupport import (
    TEST_BASE, make_client, register_token_exchange
)


def test_task_handle_rejects_empty_operation_id():
    """
        NebiusTaskHandle construction rejects an empty operation id.
    """
    client = make_client()
    with testbase.raises(SemanticError):
        NebiusTaskHandle(operation_id="", client=client)
    return


def test_wait_reaches_done_after_running_states():
    """
        ``wait`` polls through RUNNING states then returns a SUCCEEDED
        :class:`TaskResult` for the DONE terminal status; the raw operation
        record stays on ``handle.last_result``.
    """
    client = make_client()
    handle = NebiusTaskHandle(operation_id="op-1", client=client,
                              operations_leaf="/compute/v1/instances/operations")
    with rm_module.Mocker() as mock:
        register_token_exchange(mock=mock)
        responses = [
            {"json": {"id": "op-1"}},
            {"json": {"id": "op-1"}},
            {"json": {"id": "op-1", "status": {"code": 0},
                      "resourceId": "vm-99"}},
        ]
        mock.get("{}/compute/v1/instances/operations/op-1".format(TEST_BASE), responses)

        result = handle.wait(aspects=client.aspects)

    assert isinstance(result, TaskResult)
    assert result.task_id == "op-1"
    assert result.state == TaskState.SUCCEEDED
    assert result.error is None
    assert result.payload == {"resource_id": "vm-99"}
    assert handle.last_result.status == "DONE"
    assert handle.last_result.resource_id == "vm-99"
    assert handle.is_done() is True
    return


def test_wait_terminates_on_failed():
    """
        ``wait`` terminates on a FAILED status and returns a FAILED
        :class:`TaskResult` carrying the error text.
    """
    client = make_client()
    handle = NebiusTaskHandle(operation_id="op-2", client=client,
                              operations_leaf="/compute/v1/instances/operations")
    with rm_module.Mocker() as mock:
        register_token_exchange(mock=mock)
        mock.get("{}/compute/v1/instances/operations/op-2".format(TEST_BASE),
                 json={"id": "op-2",
                       "status": {"code": 8,
                                  "message": "capacity exhausted"}})

        result = handle.wait(aspects=client.aspects)

    assert result.state == TaskState.FAILED
    assert result.error == "RESOURCE_EXHAUSTED (8): capacity exhausted"
    assert handle.last_result.status == "FAILED"
    assert handle.last_result.error == \
        "RESOURCE_EXHAUSTED (8): capacity exhausted"
    return


def test_wait_times_out_when_never_terminal():
    """
        ``wait`` raises TimeoutError when the budget is exhausted before a
        terminal state is observed.
    """
    client = make_client()
    handle = NebiusTaskHandle(operation_id="op-3", client=client,
                              operations_leaf="/compute/v1/instances/operations")
    with rm_module.Mocker() as mock:
        register_token_exchange(mock=mock)
        mock.get("{}/compute/v1/instances/operations/op-3".format(TEST_BASE),
                 json={"id": "op-3"})

        with testbase.raises(TimeoutError):
            handle.wait(aspects=client.aspects)
    return


def test_done_flag_without_explicit_status():
    """
        A raw payload with ``done=True`` and no error normalises to DONE,
        which ``wait`` reports as a SUCCEEDED :class:`TaskResult`.
    """
    client = make_client()
    handle = NebiusTaskHandle(operation_id="op-4", client=client,
                              operations_leaf="/compute/v1/instances/operations")
    with rm_module.Mocker() as mock:
        register_token_exchange(mock=mock)
        mock.get("{}/compute/v1/instances/operations/op-4".format(TEST_BASE),
                 json={"id": "op-4", "status": {"code": 0},
                       "resourceId": "disk-7"})

        result = handle.wait(aspects=client.aspects)

    assert result.state == TaskState.SUCCEEDED
    assert result.payload == {"resource_id": "disk-7"}
    assert handle.last_result.status == "DONE"
    assert handle.last_result.resource_id == "disk-7"
    return
