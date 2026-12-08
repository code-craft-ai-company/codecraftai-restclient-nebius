"""
    .. module:: nebiusjwt
        :platform: Darwin, Linux, Unix, Windows
        :synopsis: Signs the short-lived RS256 JWT a Nebius service account
                   exchanges for an IAM access token.

    The claims follow the nebius/api README ("Service Account Authentication":
    RS256, ``kid`` = public key ID, ``iss`` = ``sub`` = service account ID, a
    short ``exp``) and the official SDK (PyPI ``nebius`` 0.6.50,
    ``nebius/base/service_account/service_account.py``: ``aud``
    ``token-service.iam.new.nebiuscloud.net``, ``iat``, a one-minute lifetime).
    Signing uses ``cryptography``, imported when a key is loaded.

    .. moduleauthor:: Myron Walker <myron.walker@gmail.com>
"""

__author__ = "Myron Walker"
__copyright__ = "Copyright 2026, Code Craft AI LLC"
__credits__ = []


import base64
import json

from typing import Any, Dict

from ccai.errors.exceptions import ConfigurationError


# Audience of the service-account JWT (SDK service_account.py).
NEBIUS_JWT_AUDIENCE = "token-service.iam.new.nebiuscloud.net"

# Lifetime of the service-account JWT in seconds; it is used once, for the
# exchange (SDK service_account.py: timedelta(minutes=1)).
NEBIUS_JWT_LIFETIME_SECONDS = 60

NEBIUS_JWT_ALGORITHM = "RS256"


def _b64url(data: bytes) -> str:
    """
        Encode bytes as unpadded base64url (RFC 7515, section 2).

        :param data: The bytes to encode.

        :returns: The encoded text.
    """
    rtnval = base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")
    return rtnval


def load_rsa_private_key(*, pem: str) -> Any:
    """
        Load the RSA private key of a service-account authorized key.

        :param pem: The PEM-encoded, unencrypted private key.

        :returns: A ``cryptography`` ``RSAPrivateKey``.

        :raises: :class:`ConfigurationError` when ``cryptography`` is not
            installed, or the key is not an unencrypted RSA private key.  The
            message never contains key material.
    """
    try:
        from cryptography.exceptions import UnsupportedAlgorithm
        from cryptography.hazmat.primitives.asymmetric.rsa import (
            RSAPrivateKey
        )
        from cryptography.hazmat.primitives.serialization import (
            load_pem_private_key
        )
    except ImportError as xcpt:
        raise ConfigurationError(
            "Signing the Nebius service-account JWT requires the "
            "'cryptography' package (a declared dependency of "
            "codecraftai-restclient-nebius); it is not installed."
        ) from xcpt

    try:
        key = load_pem_private_key(pem.encode("utf-8"), password=None)
    except (ValueError, TypeError, UnsupportedAlgorithm):
        # The cryptography message is not chained: it may quote key bytes.
        raise ConfigurationError(
            "The Nebius service-account 'private_key' could not be loaded; "
            "it must be an unencrypted PEM-encoded RSA private key."
        ) from None

    if not isinstance(key, RSAPrivateKey):
        raise ConfigurationError(
            "The Nebius service-account 'private_key' must be an RSA key "
            "(the JWT is signed with RS256)."
        )

    rtnval = key
    return rtnval


def sign_service_account_jwt(*, private_key: Any, service_account_id: str,
                             public_key_id: str, now: float,
                             lifetime: int = NEBIUS_JWT_LIFETIME_SECONDS
                             ) -> str:
    """
        Build and sign the JWT a service account exchanges for an access
        token.

        :param private_key: The ``RSAPrivateKey`` from
            :func:`load_rsa_private_key`.
        :param service_account_id: The service account ID (``iss``, ``sub``).
        :param public_key_id: The authorized key ID (header ``kid``).
        :param now: The current epoch time (``iat``).
        :param lifetime: Seconds until ``exp``.

        :returns: The compact JWS ``header.claims.signature``.
    """
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import padding

    issued_at = int(now)
    header: Dict[str, Any] = {"alg": NEBIUS_JWT_ALGORITHM, "typ": "JWT",
                              "kid": public_key_id}
    claims: Dict[str, Any] = {
        "iss": service_account_id,
        "sub": service_account_id,
        "aud": NEBIUS_JWT_AUDIENCE,
        "iat": issued_at,
        "exp": issued_at + int(lifetime),
    }

    signing_input = "{}.{}".format(
        _b64url(json.dumps(header, separators=(",", ":")).encode("utf-8")),
        _b64url(json.dumps(claims, separators=(",", ":")).encode("utf-8")),
    )
    signature = private_key.sign(signing_input.encode("ascii"),
                                 padding.PKCS1v15(), hashes.SHA256())

    rtnval = "{}.{}".format(signing_input, _b64url(signature))
    return rtnval
