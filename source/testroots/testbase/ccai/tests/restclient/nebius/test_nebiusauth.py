"""
    .. module:: test_nebiusauth
        :platform: Darwin, Linux, Unix, Windows
        :synopsis: Tests for Nebius authentication (D80): a service-account
                   key signs a fresh RS256 JWT for every token exchange
                   (verified here with a real RSA key), and a token-only
                   credential is a static IAM access token.

    The JWT shape follows the nebius/api README ("Service Account
    Authentication") and the official SDK (PyPI ``nebius`` 0.6.50,
    ``nebius/base/service_account/service_account.py``).  The key-form tests
    need ``cryptography`` and codecraftai-credentials 1.6.0; without them they
    skip.

    .. moduleauthor:: Myron Walker <myron.walker@gmail.com>
"""

__author__ = "Myron Walker"
__copyright__ = "Copyright 2026, Code Craft AI LLC"
__credits__ = []


import base64
import inspect
import json
import time
import urllib.parse

import requests_mock as rm_module

from ccai import testbase

from ccai.errors.exceptions import ConfigurationError, SkipError

from ccai.credentials.nebiusserviceaccountcredential import (
    NebiusServiceAccountCredential
)

from ccai.restclient.nebius.exceptions.nebiusexceptions import (
    NebiusAuthenticationError
)
from ccai.restclient.nebius.nebiusclient import NebiusClient
from ccai.restclient.nebius.nebiusjwt import (
    NEBIUS_JWT_AUDIENCE, NEBIUS_JWT_LIFETIME_SECONDS
)

from .testsupport import (
    TEST_AUTH_HOST, TEST_BASE, TEST_HOST, TEST_TOKEN_EXCHANGE_URL,
    fast_aspects, make_client, make_token_client
)


SA_ID = "serviceaccount-e00test"
KEY_ID = "publickey-e00test"

_KEY_CACHE = {}


def _require_key_support():
    """
        Skip unless ``cryptography`` and the credentials key form exist.

        :returns: The ``cryptography`` RSA private key used by the tests.
    """
    params = inspect.signature(NebiusServiceAccountCredential).parameters
    if "private_key" not in params:
        raise SkipError("codecraftai-credentials without the service-account "
                        "key form (needs 1.6.0).")
    try:
        from cryptography.hazmat.primitives.asymmetric import rsa
    except ImportError:
        raise SkipError("'cryptography' is not installed.")
    if "key" not in _KEY_CACHE:
        _KEY_CACHE["key"] = rsa.generate_private_key(public_exponent=65537,
                                                     key_size=2048)
    rtnval = _KEY_CACHE["key"]
    return rtnval


def _pem_of(key) -> str:
    from cryptography.hazmat.primitives import serialization

    rtnval = key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption()).decode("ascii")
    return rtnval


def _key_client(key) -> NebiusClient:
    credential = NebiusServiceAccountCredential(
        identifier="nebius-key", categories=["hpc-venue"],
        service_account_id=SA_ID, public_key_id=KEY_ID,
        private_key=_pem_of(key))
    rtnval = NebiusClient(credential=credential, host=TEST_HOST,
                          aspects=fast_aspects(), auth_host=TEST_AUTH_HOST)
    return rtnval


def _b64decode(part: str) -> bytes:
    rtnval = base64.urlsafe_b64decode(part + "=" * (-len(part) % 4))
    return rtnval


def _verified_jwt(token: str, key):
    """
        Verify an RS256 JWT against the key and return (header, claims).
    """
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import padding

    header_b64, claims_b64, signature_b64 = token.split(".")
    key.public_key().verify(_b64decode(signature_b64),
                            "{}.{}".format(header_b64,
                                           claims_b64).encode("ascii"),
                            padding.PKCS1v15(), hashes.SHA256())
    rtnval = (json.loads(_b64decode(header_b64)),
              json.loads(_b64decode(claims_b64)))
    return rtnval


def _exchanges(mock):
    rtnval = [urllib.parse.parse_qs(r.text) for r in mock.request_history
              if r.url == TEST_TOKEN_EXCHANGE_URL]
    return rtnval


def _register_exchange(mock, tokens=("minted-1", "minted-2", "minted-3")):
    mock.post(TEST_TOKEN_EXCHANGE_URL,
              [{"json": {"access_token": t, "expires_in": 43200}}
               for t in tokens])
    return


# ----------------------------------------------------------------------
# Service-account key: signed JWT per exchange
# ----------------------------------------------------------------------

def test_key_credential_exchanges_a_verified_rs256_jwt():
    key = _require_key_support()
    client = _key_client(key)
    with rm_module.Mocker() as mock:
        _register_exchange(mock)
        mock.get("{}/iam/v1/tenants".format(TEST_BASE), json={})
        before = int(time.time())
        client.projects.list()
        after = int(time.time())
        exchanges = _exchanges(mock)
        resource_req = mock.request_history[-1]

    assert client.uses_service_account_key is True
    assert len(exchanges) == 1
    form = exchanges[0]
    assert form["grant_type"] == [
        "urn:ietf:params:oauth:grant-type:token-exchange"]
    assert form["requested_token_type"] == [
        "urn:ietf:params:oauth:token-type:access_token"]
    assert form["subject_token_type"] == [
        "urn:ietf:params:oauth:token-type:jwt"]
    header, claims = _verified_jwt(form["subject_token"][0], key)
    assert header == {"alg": "RS256", "typ": "JWT", "kid": KEY_ID}
    assert claims["iss"] == SA_ID
    assert claims["sub"] == SA_ID
    assert claims["aud"] == NEBIUS_JWT_AUDIENCE
    assert before <= claims["iat"] <= after
    assert claims["exp"] - claims["iat"] == NEBIUS_JWT_LIFETIME_SECONDS
    assert resource_req.headers["Authorization"] == "Bearer minted-1"
    assert SA_ID not in resource_req.headers["Authorization"]
    return


def test_key_credential_caches_then_remints_with_a_new_jwt():
    key = _require_key_support()
    client = _key_client(key)
    with rm_module.Mocker() as mock:
        _register_exchange(mock)
        mock.get("{}/iam/v1/tenants".format(TEST_BASE), json={})
        client.projects.list()
        client.projects.list()
        cached_count = len(_exchanges(mock))
        client._access_token_expiry = time.time() - 1.0
        client.projects.list()
        exchanges = _exchanges(mock)
        last = mock.request_history[-1]

    assert cached_count == 1
    assert len(exchanges) == 2
    _verified_jwt(exchanges[1]["subject_token"][0], key)
    assert last.headers["Authorization"] == "Bearer minted-2"
    return


def test_key_credential_remints_once_after_401_with_the_same_key():
    key = _require_key_support()
    client = _key_client(key)
    with rm_module.Mocker() as mock:
        _register_exchange(mock)
        post = mock.post("{}/compute/v1/instances/start".format(TEST_BASE), [
            {"status_code": 401, "json": {"code": 16, "message": "expired"}},
            {"json": {"id": "op-1", "resourceId": "computeinstance-1"}},
        ])
        client.vms.power_on(vm_id="computeinstance-1")
        first, second = post.request_history
        exchanges = _exchanges(mock)

    assert len(exchanges) == 2
    assert first.headers["Authorization"] == "Bearer minted-1"
    assert second.headers["Authorization"] == "Bearer minted-2"
    assert first.headers["X-Idempotency-Key"] == \
        second.headers["X-Idempotency-Key"]
    return


def test_unloadable_private_key_is_a_configuration_error():
    _require_key_support()
    credential = NebiusServiceAccountCredential(
        identifier="nebius-key", categories=["hpc-venue"],
        service_account_id=SA_ID, public_key_id=KEY_ID,
        private_key="-----BEGIN PRIVATE KEY-----\nbm90LWEta2V5\n"
                    "-----END PRIVATE KEY-----\n")
    with testbase.raises(ConfigurationError) as caught:
        NebiusClient(credential=credential, host=TEST_HOST,
                     auth_host=TEST_AUTH_HOST)
    assert "bm90LWEta2V5" not in str(caught.value)
    return


# ----------------------------------------------------------------------
# Token only: a static IAM access token
# ----------------------------------------------------------------------

def test_token_credential_is_sent_as_a_static_bearer():
    client = make_token_client()
    with rm_module.Mocker() as mock:
        exchange = mock.post(TEST_TOKEN_EXCHANGE_URL, json={})
        mock.get("{}/iam/v1/tenants".format(TEST_BASE), json={})
        client.projects.list()
        client.projects.list()
        sent = mock.request_history[-1]
        exchanged = exchange.called

    assert client.uses_service_account_key is False
    assert exchanged is False
    assert sent.headers["Authorization"] == "Bearer svc-account-jwt-assertion"
    return


def test_static_token_401_is_final_and_says_why():
    client = make_token_client()
    with rm_module.Mocker() as mock:
        exchange = mock.post(TEST_TOKEN_EXCHANGE_URL, json={})
        tenants = mock.get("{}/iam/v1/tenants".format(TEST_BASE),
                           status_code=401,
                           json={"code": 16, "message": "unauthenticated"})
        with testbase.raises(NebiusAuthenticationError) as caught:
            client.projects.list()
        calls = tenants.call_count
        exchanged = exchange.called

    assert calls == 1
    assert exchanged is False
    assert "static IAM access token" in str(caught.value)
    assert "svc-account-jwt-assertion" not in str(caught.value)
    return
