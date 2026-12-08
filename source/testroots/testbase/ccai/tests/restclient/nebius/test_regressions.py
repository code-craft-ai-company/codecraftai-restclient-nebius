"""
    .. module:: test_regressions
        :platform: Darwin, Linux, Unix, Windows
        :synopsis: Regression tests for the December 2026 fixes — the IAM
                   token exchange (MYT-201, MYT-872), pre-completed handles
                   for existing resources (MYT-446), catchable API errors
                   (MYT-447), mixed address families (MYT-796), ITaskHandle
                   conformance (MYT-797), one reused session (MYT-798),
                   constructor aspects (MYT-453) and Aspects-driven polling
                   (D31).

    .. moduleauthor:: Myron Walker <myron.walker@gmail.com>
"""

__author__ = "Myron Walker"
__copyright__ = "Copyright 2026, Code Craft AI LLC"
__credits__ = []


import time
import urllib.parse

import requests
import requests_mock as rm_module

from requests.exceptions import ConnectTimeout, ReadTimeout

from ccai import testbase

from ccai.interfaces.itaskhandle import ITaskHandle, TaskResult, TaskState

from ccai.restclient.nebius.apigroups.groupsupport import (
    iter_pages, raise_for_status
)
from ccai.restclient.nebius.apigroups.subnetsgroup import cidr_contained
from ccai.restclient.nebius.aspectsnebius import AspectsNebius
from ccai.restclient.nebius.exceptions.nebiusexceptions import NebiusApiError
from ccai.restclient.nebius.model.nebiusoperationresult import (
    NebiusOperationResult
)
from ccai.restclient.nebius.model.nebiustaskhandle import NebiusTaskHandle
from ccai.restclient.nebius.nebiusclient import (
    NEBIUS_AUTH_HOST, NebiusClient
)
from ccai.restclient.nebius.specs.nebiusfilesystemspec import (
    NebiusFilesystemSpec
)

from .testsupport import (
    TEST_BASE, TEST_HOST, TEST_TOKEN_EXCHANGE_URL, fast_aspects, make_client,
    make_credential, register_token_exchange
)


# ----------------------------------------------------------------------
# MYT-201 / MYT-872: documented RFC 8693 token exchange
# ----------------------------------------------------------------------

def test_token_exchange_is_a_form_post_to_the_iam_endpoint():
    client = make_client()
    with rm_module.Mocker() as mock:
        register_token_exchange(mock=mock)
        mock.get("{}/iam/v1/tenants".format(TEST_BASE), json={"items": []})
        client.projects.list()
        exchange = mock.request_history[0]

    assert exchange.method == "POST"
    assert exchange.url == TEST_TOKEN_EXCHANGE_URL
    assert exchange.headers["Content-Type"].startswith(
        "application/x-www-form-urlencoded")
    assert "Authorization" not in exchange.headers
    form = urllib.parse.parse_qs(exchange.text)
    subject_token = form.pop("subject_token")
    assert len(subject_token) == 1 and subject_token[0].count(".") == 2
    assert form == {
        "grant_type": ["urn:ietf:params:oauth:grant-type:token-exchange"],
        "requested_token_type": [
            "urn:ietf:params:oauth:token-type:access_token"],
        "subject_token_type": ["urn:ietf:params:oauth:token-type:jwt"],
    }
    return


def test_token_exchange_host_defaults_to_auth_eu():
    client = NebiusClient(credential=make_credential(), host=TEST_HOST)

    assert NEBIUS_AUTH_HOST == "auth.eu.nebius.com"
    assert client.token_exchange_url == \
        "https://auth.eu.nebius.com/oauth2/token/exchange"
    return


def test_token_expiry_follows_expires_in():
    client = make_client()
    with rm_module.Mocker() as mock:
        mock.post(TEST_TOKEN_EXCHANGE_URL,
                  json={"access_token": "tok", "expires_in": 900,
                        "token_type": "Bearer"})
        mock.get("{}/iam/v1/tenants".format(TEST_BASE), json={"items": []})
        before = time.time()
        client.projects.list()
        after = time.time()

    assert before + 900 <= client._access_token_expiry <= after + 900
    return


# ----------------------------------------------------------------------
# MYT-446: an existing filesystem's handle is complete without polling
# ----------------------------------------------------------------------

def test_existing_filesystem_handle_is_complete():
    client = make_client()
    with rm_module.Mocker() as mock:
        register_token_exchange(mock=mock)
        mock.get("{}/compute/v1/filesystems/get-by-name".format(TEST_BASE),
                 json={"metadata": {"id": "filestorage-abc",
                                    "name": "fs-a"}})
        spec = NebiusFilesystemSpec(parent_id="project-1", name="fs-a",
                                    size_bytes=1 << 30)
        _, handle = client.filesystems.create(spec=spec)
        result = handle.wait(aspects=fast_aspects())
        polled = [r.url for r in mock.request_history
                  if "/operations/" in r.url]

    assert polled == []
    assert handle.is_done() is True
    assert result.state == TaskState.SUCCEEDED
    assert result.payload == {"resource_id": "filestorage-abc"}
    return


# ----------------------------------------------------------------------
# MYT-447: remote failures are catchable runtime errors
# ----------------------------------------------------------------------

class _Response:
    def __init__(self, *, status_code: int, text: str) -> None:
        self.status_code = status_code
        self.text = text
        return


def test_server_error_is_a_nebius_api_error():
    with testbase.raises(NebiusApiError) as caught:
        raise_for_status(response=_Response(status_code=503,
                                            text="service unavailable"),
                         action="list vms")

    assert isinstance(caught.value, Exception)
    assert caught.value.status == 503
    assert caught.value.body == "service unavailable"
    return


def test_page_without_items_is_a_nebius_api_error():
    def fetch_page(cursor):
        rtnval = {"unexpected": []}
        return rtnval

    with testbase.raises(NebiusApiError):
        list(iter_pages(fetch_page=fetch_page))
    return


def test_create_without_operation_id_is_a_nebius_api_error():
    client = make_client()
    with rm_module.Mocker() as mock:
        register_token_exchange(mock=mock)
        mock.get("{}/compute/v1/filesystems/get-by-name".format(TEST_BASE),
                 status_code=404, json={"code": 5, "message": "not found"})
        mock.post("{}/compute/v1/filesystems".format(TEST_BASE),
                  json={"resource": {"id": "filestorage-new",
                                     "name": "fs-a"}})
        spec = NebiusFilesystemSpec(parent_id="project-1", name="fs-a",
                                    size_bytes=1 << 30)
        with testbase.raises(NebiusApiError):
            client.filesystems.create(spec=spec)
    return


# ----------------------------------------------------------------------
# MYT-796: mixed address families are "not contained", not a TypeError
# ----------------------------------------------------------------------

def test_mixed_address_families_are_not_contained():
    assert cidr_contained(parent_cidr="10.0.0.0/16",
                          child_cidr="fd00::/64") is False
    assert cidr_contained(parent_cidr="fd00::/48",
                          child_cidr="10.0.1.0/24") is False
    return


# ----------------------------------------------------------------------
# MYT-797: the handle satisfies the ITaskHandle protocol
# ----------------------------------------------------------------------

def test_task_handle_satisfies_itaskhandle():
    handle = NebiusTaskHandle(operation_id="op-1", client=make_client())

    assert isinstance(handle, ITaskHandle)
    return


def test_cancel_is_a_no_op_when_terminal_and_unsupported_otherwise():
    done = NebiusOperationResult(id="op-1", done=True, status="DONE")
    finished = NebiusTaskHandle(operation_id="op-1", client=make_client(),
                                result=done)
    finished.cancel(aspects=fast_aspects())

    running = NebiusTaskHandle(operation_id="op-2", client=make_client())
    with testbase.raises(NotImplementedError):
        running.cancel(aspects=fast_aspects())
    return


def test_wait_returns_a_task_result_and_keeps_the_raw_result():
    expected_states = {"DONE": TaskState.SUCCEEDED,
                       "FAILED": TaskState.FAILED,
                       "CANCELLED": TaskState.CANCELLED}

    for status, expected_state in expected_states.items():
        raw = NebiusOperationResult(id="op-1", done=True, status=status,
                                    error="detail", resource_id="vm-1")
        handle = NebiusTaskHandle(operation_id="op-1", client=make_client(),
                                  result=raw)

        result = handle.wait(aspects=fast_aspects())

        assert isinstance(result, TaskResult)
        assert result.task_id == "op-1"
        assert result.state == expected_state
        assert result.payload == {"resource_id": "vm-1"}
        if status == "FAILED":
            assert result.error == "detail"
        else:
            assert result.error is None
        assert handle.last_result is raw

    unpolled = NebiusTaskHandle(operation_id="op-2", client=make_client())
    assert unpolled.last_result is None
    return


# ----------------------------------------------------------------------
# MYT-798: one reused session; aspects.session honoured; close()
# ----------------------------------------------------------------------

def test_one_session_is_reused_and_closable():
    client = make_client()
    with rm_module.Mocker() as mock:
        register_token_exchange(mock=mock)
        mock.get("{}/iam/v1/tenants".format(TEST_BASE), json={"items": []})
        client.regions.list()
        first = client._session
        client.regions.list()
        second = client._session

    assert first is not None
    assert first is second
    assert "Authorization" not in first.headers

    closed = []
    first.close = lambda: closed.append(True)
    client.close()
    assert closed == [True]
    assert client._session is None
    return


def test_aspects_session_is_used():
    class RecordingSession(requests.Session):
        def __init__(self):
            super().__init__()
            self.urls = []
            return

        def request(self, *args, **kwargs):
            self.urls.append(kwargs.get("url", args[1] if len(args) > 1 else None))
            return super().request(*args, **kwargs)

    recording = RecordingSession()
    client = make_client()
    aspects = AspectsNebius(completion_timeout=2.0, completion_interval=0.01,
                            session=recording)
    with rm_module.Mocker() as mock:
        register_token_exchange(mock=mock)
        mock.get("{}/iam/v1/tenants".format(TEST_BASE), json={"items": []})
        client.regions.list(aspects=aspects)
        sent = mock.request_history[-1]

    assert "{}/iam/v1/tenants".format(TEST_BASE) in recording.urls
    assert sent.headers["Authorization"] == "Bearer minted-access-token-001"
    assert client._session is None
    return


# ----------------------------------------------------------------------
# MYT-453: the constructor aspects apply when a call omits aspects
# ----------------------------------------------------------------------

def test_constructor_aspects_apply_when_call_omits_them():
    aspects = AspectsNebius(page_size=7)
    client = NebiusClient(credential=make_credential(), host=TEST_HOST,
                          aspects=aspects, auth_host="auth.nebius.test")
    with rm_module.Mocker() as mock:
        register_token_exchange(mock=mock)
        mock.get("{}/iam/v1/tenants".format(TEST_BASE), json={"items": []})
        client.regions.list()
        sent = mock.request_history[-1]

    assert sent.qs["pagesize"] == ["7"]
    assert client.resolve_aspects(aspects=None) is aspects
    return


def test_reauthenticate_false_does_not_remint_on_401():
    client = make_client()
    aspects = AspectsNebius(completion_timeout=2.0, completion_interval=0.01,
                            reauthenticate=False)
    with rm_module.Mocker() as mock:
        register_token_exchange(mock=mock)
        mock.get("{}/iam/v1/tenants".format(TEST_BASE), status_code=401,
                 json={"error": "unauthorized"})
        try:
            client.regions.list(aspects=aspects)
        except Exception:
            pass
        mints = [r for r in mock.request_history if r.method == "POST"]

    assert len(mints) == 1
    return


# ----------------------------------------------------------------------
# D31: which failed polls are repeated comes from the caller's aspects
# ----------------------------------------------------------------------

class _PollingClient:
    """
        A stand-in client whose operation polls raise the queued exceptions
        before answering with a terminal status.
    """

    def __init__(self, *, failures):
        self._failures = list(failures)
        self.calls = 0
        self.aspects = fast_aspects()
        return

    def get_operation(self, *, operation_id, aspects):
        self.calls = self.calls + 1
        if len(self._failures) > 0:
            raise self._failures.pop(0)
        rtnval = NebiusOperationResult(id=operation_id, done=True,
                                       status="DONE")
        return rtnval


def test_wait_repeats_an_allowed_connection_failure():
    client = _PollingClient(failures=[ConnectTimeout("connect")])
    handle = NebiusTaskHandle(operation_id="op-1", client=client)

    result = handle.wait(aspects=fast_aspects())

    assert client.calls == 2
    assert result.state == TaskState.SUCCEEDED
    return


def test_wait_propagates_a_failure_the_aspects_do_not_allow():
    client = _PollingClient(failures=[ReadTimeout("read")])
    handle = NebiusTaskHandle(operation_id="op-1", client=client)

    with testbase.raises(ReadTimeout):
        handle.wait(aspects=fast_aspects())

    assert client.calls == 1
    return


def test_wait_honours_allowed_connection_exceptions():
    client = _PollingClient(failures=[ReadTimeout("read")])
    handle = NebiusTaskHandle(operation_id="op-1", client=client)
    aspects = AspectsNebius(completion_timeout=2.0, completion_interval=0.01,
                            allowed_connection_exceptions=(ReadTimeout,))

    result = handle.wait(aspects=aspects)

    assert client.calls == 2
    assert result.state == TaskState.SUCCEEDED
    return


def test_wait_without_aspects_uses_the_client_aspects():
    client = _PollingClient(failures=[])
    handle = NebiusTaskHandle(operation_id="op-1", client=client)

    result = handle.wait()

    assert result.state == TaskState.SUCCEEDED
    return
