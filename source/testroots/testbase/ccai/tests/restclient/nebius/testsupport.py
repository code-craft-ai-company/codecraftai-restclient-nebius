"""
    .. module:: testsupport
        :platform: Darwin, Linux, Unix, Windows
        :synopsis: Shared helpers for the Nebius interop client tests.

    .. moduleauthor:: Myron Walker <myron.walker@gmail.com>
"""

__author__ = "Myron Walker"
__copyright__ = "Copyright 2026, Code Craft AI LLC"
__credits__ = []


from ccai.credentials.nebiusserviceaccountcredential import (
    NebiusServiceAccountCredential
)

from ccai.restclient.nebius.aspectsnebius import AspectsNebius
from ccai.restclient.nebius.nebiusclient import NebiusClient


TEST_HOST = "api.nebius.test"
TEST_BASE = "https://{}".format(TEST_HOST)

TEST_AUTH_HOST = "auth.nebius.test"
TEST_TOKEN_EXCHANGE_URL = "https://{}/oauth2/token/exchange".format(
    TEST_AUTH_HOST)
TEST_TOKEN_EXCHANGE_PATH = "/oauth2/token/exchange"


def make_credential() -> NebiusServiceAccountCredential:
    """
        Build a deterministic Nebius service-account credential.

        :returns: A :class:`NebiusServiceAccountCredential`.
    """
    rtnval = NebiusServiceAccountCredential(
        identifier="nebius-test", categories=["hpc-venue"],
        token="svc-account-jwt-assertion",
    )
    return rtnval


def fast_aspects() -> AspectsNebius:
    """
        Build aspects with a short polling budget for deterministic tests.

        :returns: An :class:`AspectsNebius`.
    """
    rtnval = AspectsNebius(completion_timeout=2.0, completion_interval=0.01)
    return rtnval


def make_client() -> NebiusClient:
    """
        Build a :class:`NebiusClient` bound to the test host.

        :returns: A :class:`NebiusClient`.
    """
    rtnval = NebiusClient(credential=make_credential(), host=TEST_HOST,
                          aspects=fast_aspects(), auth_host=TEST_AUTH_HOST)
    return rtnval


def register_token_exchange(*, mock) -> None:
    """
        Register the IAM token-exchange endpoint (RFC 8693) on a mocker.

        :param mock: A ``requests_mock`` Mocker.

        :returns: ``None``.
    """
    mock.post(TEST_TOKEN_EXCHANGE_URL,
              json={"access_token": "minted-access-token-001",
                    "expires_in": 3600})
    return
