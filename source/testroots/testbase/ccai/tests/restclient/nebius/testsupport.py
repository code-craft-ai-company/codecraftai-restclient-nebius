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
        service_account_id="serviceaccount-e00test",
        public_key_id="publickey-e00test",
        private_key=_test_private_key_pem(),
    )
    return rtnval


_TEST_KEY_PEM = []


def _test_private_key_pem() -> str:
    """
        A throw-away RSA key, generated once per run, for signing the
        service-account JWT in tests.

        :returns: The PEM-encoded private key.
    """
    if len(_TEST_KEY_PEM) == 0:
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric import rsa

        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        _TEST_KEY_PEM.append(key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.PKCS8,
            encryption_algorithm=serialization.NoEncryption()
        ).decode("ascii"))
    rtnval = _TEST_KEY_PEM[0]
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


def make_token_client() -> NebiusClient:
    """
        Build a :class:`NebiusClient` bound to the test host whose credential
        is the static-token form (no token exchange; the token is the bearer).

        :returns: A :class:`NebiusClient`.
    """
    credential = NebiusServiceAccountCredential(
        identifier="nebius-test", categories=["hpc-venue"],
        token="svc-account-jwt-assertion",
    )
    rtnval = NebiusClient(credential=credential, host=TEST_HOST,
                          aspects=fast_aspects(), auth_host=TEST_AUTH_HOST)
    return rtnval


def register_done_operations(*, mock) -> None:
    """
        Answer every ``<collection>/operations/{id}`` GET with a finished,
        successful ``nebius.common.v1.Operation`` of that id.
    """
    import re

    def _answer(request, context):
        op_id = request.path.rsplit("/", 1)[-1]
        rtnval = {"id": op_id, "status": {"code": 0}}
        return rtnval

    mock.get(re.compile(r".*/operations/[^/]+$"), json=_answer)
    return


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
