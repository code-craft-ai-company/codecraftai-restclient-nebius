"""
    .. module:: nebiusclient
        :platform: Darwin, Linux, Unix, Windows
        :synopsis: Module that contains the :class:`NebiusClient` REST client
                   for the Nebius IaaS GPU-cloud API.

    .. moduleauthor:: Myron Walker <myron.walker@gmail.com>
"""

__author__ = "Myron Walker"
__copyright__ = "Copyright 2026, Code Craft AI LLC"
__credits__ = []


import json
import os
import time
import uuid

from typing import Any, Dict, Optional, Tuple, Union

from requests import Response, Session

from ccai.errors.exceptions import ConfigurationError, SemanticError

from ccai.credentials.basecredential import BaseCredential
from ccai.credentials.nebiusserviceaccountcredential import (
    NebiusServiceAccountCredential
)

from ccai.restclient.base.restclientbase import RestClientBase

from ccai.restclient.nebius.aspectsnebius import (
    AspectsNebius, DEFAULT_NEBIUS_ASPECTS
)
from ccai.restclient.nebius.exceptions.nebiusexceptions import (
    NebiusAuthenticationError
)
from ccai.restclient.nebius.model.nebiusoperationresult import (
    NebiusOperationResult
)
from ccai.restclient.nebius.nebiusjwt import (
    load_rsa_private_key, sign_service_account_jwt
)
from ccai.restclient.nebius.nebiuswire import IDEMPOTENCY_KEY_HEADER
from ccai.restclient.nebius.apigroups.projectsgroup import ProjectsGroup
from ccai.restclient.nebius.apigroups.regionsgroup import RegionsGroup
from ccai.restclient.nebius.apigroups.imagesgroup import ImagesGroup
from ccai.restclient.nebius.apigroups.vpcsgroup import VpcsGroup
from ccai.restclient.nebius.apigroups.subnetsgroup import SubnetsGroup
from ccai.restclient.nebius.apigroups.securitygroupsgroup import (
    SecurityGroupsGroup
)
from ccai.restclient.nebius.apigroups.sshkeysgroup import SshKeysGroup
from ccai.restclient.nebius.apigroups.disksgroup import DisksGroup
from ccai.restclient.nebius.apigroups.placementgroupsgroup import (
    PlacementGroupsGroup
)
from ccai.restclient.nebius.apigroups.vmsgroup import VmsGroup
from ccai.restclient.nebius.apigroups.filesystemsgroup import FilesystemsGroup
from ccai.restclient.nebius.apigroups.mounttargetsgroup import (
    MountTargetsGroup
)
from ccai.restclient.nebius.apigroups.tagsgroup import TagsGroup
from ccai.restclient.nebius.apigroups.operationsgroup import OperationsGroup


# Host of the Nebius AI Cloud REST gateway (https://docs.nebius.com/rest-api;
# OpenAPI document at https://api.nebius.cloud/openapi.json).
NEBIUS_API_HOST = "api.nebius.cloud"

# HTTP methods that change state; each such call carries an
# X-Idempotency-Key (nebius/api README, "Idempotency").
_MODIFYING_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})

# Host of the Nebius IAM token-exchange service
# (https://docs.nebius.com/rest-api/authentication).
NEBIUS_AUTH_HOST = "auth.eu.nebius.com"

# Path of the RFC 8693 token-exchange endpoint on the IAM host.
NEBIUS_TOKEN_EXCHANGE_PATH = "/oauth2/token/exchange"

# RFC 8693 token-exchange form values used to swap the service-account JWT
# for an access token.
TOKEN_EXCHANGE_GRANT_TYPE = "urn:ietf:params:oauth:grant-type:token-exchange"
TOKEN_TYPE_ACCESS_TOKEN = "urn:ietf:params:oauth:token-type:access_token"
TOKEN_TYPE_JWT = "urn:ietf:params:oauth:token-type:jwt"

# Lifetime assumed for a minted access token, in seconds, when the exchange
# response carries no usable 'expires_in'; the token is re-minted when fewer
# than `aspects.token_refresh_margin_seconds` remain.
_ACCESS_TOKEN_LIFETIME_SECONDS = 3600


class NebiusClient(RestClientBase):
    """
        :class:`NebiusClient` is the typed, aspect-driven REST client for the
        Nebius AI Cloud API, through its REST gateway ``api.nebius.cloud``
        (https://docs.nebius.com/rest-api: "generated from the same Protocol
        Buffer service definitions as the gRPC API").  It is built on
        :class:`RestClientBase`.

        Authentication depends on the credential form.  With a
        service-account authorized key (``service_account_id``,
        ``public_key_id``, ``private_key``) the client signs a fresh RS256
        JWT for every exchange, exchanges it for an IAM access token
        (nebius/api README, "Service Account Authentication"), caches the
        token until shortly before ``expires_in`` and re-mints it after a
        401.  With only ``token`` the token is a static IAM access token sent
        as the bearer token; there is no exchange and a 401 is final.  The API surface is exposed
        through api groups (``projects``, ``regions``, ``images``, ``vpcs``,
        ``subnets``, ``security_groups``, ``ssh_keys``, ``disks``,
        ``placement_groups``, ``vms``, ``filesystems``, ``mount_targets``,
        ``tags``, ``operations``).

        All HTTP behaviour is carried by :class:`AspectsNebius`; no
        behaviour-modifying decorators are used.
    """

    def __init__(self, *, credential: BaseCredential,
                 host: str = NEBIUS_API_HOST,
                 aspects: AspectsNebius = DEFAULT_NEBIUS_ASPECTS,
                 auth_host: str = NEBIUS_AUTH_HOST) -> None:
        """
            Initialize the Nebius REST client.

            :param credential: A :class:`NebiusServiceAccountCredential`.
            :param host: Override host name for the REST endpoint.
            :param aspects: Default :class:`AspectsNebius` applied when a
                call omits an explicit aspects argument.
            :param auth_host: Host name of the IAM token-exchange service
                (default ``auth.eu.nebius.com``); the service-account JWT is
                exchanged at ``https://<auth_host>/oauth2/token/exchange``.

            :returns: ``None``.

            :raises: :class:`ConfigurationError` when ``credential`` is not a
                :class:`NebiusServiceAccountCredential`, carries neither a
                token nor a service-account key, or its private key cannot be
                loaded (or ``cryptography`` is not installed).
        """
        if not isinstance(credential, NebiusServiceAccountCredential):
            err_msg_lines = [
                "NebiusClient requires a NebiusServiceAccountCredential."
            ]
            err_msg_lines.append(
                "EXPECTED: NebiusServiceAccountCredential"
            )
            err_msg_lines.append(
                "FOUND: {}".format(type(credential).__name__)
            )
            err_msg = os.linesep.join(err_msg_lines)
            raise ConfigurationError(err_msg)

        # Read with getattr: credentials releases before 1.6.0 have only the
        # token form.
        uses_key = getattr(credential, "has_service_account_key",
                           False) is True
        signing_key: Any = None
        if uses_key:
            signing_key = load_rsa_private_key(pem=credential.private_key)
        elif credential.token is None or len(credential.token) == 0:
            raise ConfigurationError(
                "NebiusClient requires a credential carrying a non-empty "
                "IAM access token or a service-account key."
            )

        if auth_host is None or len(auth_host) == 0:
            raise ConfigurationError(
                "NebiusClient requires a non-empty 'auth_host' for the "
                "token exchange."
            )

        super().__init__(host=host, credential=credential, aspects=aspects)

        self._auth_host = auth_host
        self._uses_service_account_key = uses_key
        self._signing_key = signing_key
        self._access_token: Optional[str] = None
        self._access_token_expiry: float = 0.0

        self._projects = ProjectsGroup(self)
        self._regions = RegionsGroup(self)
        self._images = ImagesGroup(self)
        self._vpcs = VpcsGroup(self)
        self._subnets = SubnetsGroup(self)
        self._security_groups = SecurityGroupsGroup(self)
        self._ssh_keys = SshKeysGroup(self)
        self._disks = DisksGroup(self)
        self._placement_groups = PlacementGroupsGroup(self)
        self._vms = VmsGroup(self)
        self._filesystems = FilesystemsGroup(self)
        self._mount_targets = MountTargetsGroup(self)
        self._tags = TagsGroup(self)
        self._operations = OperationsGroup(self)
        return

    # ------------------------------------------------------------------
    # API group accessors
    # ------------------------------------------------------------------

    @property
    def projects(self) -> ProjectsGroup:
        """
            The projects api group.

            :returns: The :class:`ProjectsGroup` instance.
        """
        rtnval = self._projects
        return rtnval

    @property
    def regions(self) -> RegionsGroup:
        """
            The regions api group.

            :returns: The :class:`RegionsGroup` instance.
        """
        rtnval = self._regions
        return rtnval

    @property
    def images(self) -> ImagesGroup:
        """
            The images api group.

            :returns: The :class:`ImagesGroup` instance.
        """
        rtnval = self._images
        return rtnval

    @property
    def vpcs(self) -> VpcsGroup:
        """
            The vpcs api group.

            :returns: The :class:`VpcsGroup` instance.
        """
        rtnval = self._vpcs
        return rtnval

    @property
    def subnets(self) -> SubnetsGroup:
        """
            The subnets api group.

            :returns: The :class:`SubnetsGroup` instance.
        """
        rtnval = self._subnets
        return rtnval

    @property
    def security_groups(self) -> SecurityGroupsGroup:
        """
            The security-groups api group.

            :returns: The :class:`SecurityGroupsGroup` instance.
        """
        rtnval = self._security_groups
        return rtnval

    @property
    def ssh_keys(self) -> SshKeysGroup:
        """
            The ssh-keys api group.

            :returns: The :class:`SshKeysGroup` instance.
        """
        rtnval = self._ssh_keys
        return rtnval

    @property
    def disks(self) -> DisksGroup:
        """
            The disks api group.

            :returns: The :class:`DisksGroup` instance.
        """
        rtnval = self._disks
        return rtnval

    @property
    def placement_groups(self) -> PlacementGroupsGroup:
        """
            The placement-groups api group.

            :returns: The :class:`PlacementGroupsGroup` instance.
        """
        rtnval = self._placement_groups
        return rtnval

    @property
    def vms(self) -> VmsGroup:
        """
            The vms api group.

            :returns: The :class:`VmsGroup` instance.
        """
        rtnval = self._vms
        return rtnval

    @property
    def filesystems(self) -> FilesystemsGroup:
        """
            The filesystems api group.

            :returns: The :class:`FilesystemsGroup` instance.
        """
        rtnval = self._filesystems
        return rtnval

    @property
    def mount_targets(self) -> MountTargetsGroup:
        """
            The mount-targets api group.

            :returns: The :class:`MountTargetsGroup` instance.
        """
        rtnval = self._mount_targets
        return rtnval

    @property
    def tags(self) -> TagsGroup:
        """
            The tags api group.

            :returns: The :class:`TagsGroup` instance.
        """
        rtnval = self._tags
        return rtnval

    @property
    def operations(self) -> OperationsGroup:
        """
            The operations api group.

            :returns: The :class:`OperationsGroup` instance.
        """
        rtnval = self._operations
        return rtnval

    @property
    def token_exchange_url(self) -> str:
        """
            The URL the service-account JWT is exchanged at.

            :returns: ``https://<auth_host>/oauth2/token/exchange``.
        """
        rtnval = "https://{}{}".format(self._auth_host,
                                       NEBIUS_TOKEN_EXCHANGE_PATH)
        return rtnval

    def resolve_aspects(self, *, aspects: Optional[AspectsNebius]
                        ) -> AspectsNebius:
        """
            Resolve the aspects a call runs with: the explicit ``aspects``
            argument when given, otherwise the aspects supplied to the
            constructor.

            :param aspects: The aspects passed to the call, or ``None``.

            :returns: The :class:`AspectsNebius` to apply.
        """
        rtnval = aspects
        if rtnval is None:
            rtnval = self._aspects
        return rtnval

    # ------------------------------------------------------------------
    # Authentication
    # ------------------------------------------------------------------

    def authenticate(self) -> None:
        """
            Build the session the client owns and reuses for every call that
            does not supply its own session through ``aspects.session``.

            The bearer token is not stored on the session; it is attached to
            each request, so a re-minted token takes effect at once and the
            token exchange itself never carries a stale bearer.

            :returns: ``None``.
        """
        session = Session()
        session.verify = self._verify_certificate
        session.headers.update({"Accept": "application/json"})

        self._session = session
        return

    def close(self) -> None:
        """
            Close the session the client owns.  Sessions supplied through
            ``aspects.session`` belong to the caller and are left open.  A
            later call builds a new session.

            :returns: ``None``.
        """
        session = self._session
        self._session = None
        if session is not None:
            session.close()
        return

    @property
    def uses_service_account_key(self) -> bool:
        """
            Whether the client signs service-account JWTs and exchanges them
            (``True``) or sends a static IAM access token (``False``).

            :returns: ``True`` for the service-account key form.
        """
        return self._uses_service_account_key

    def _resolve_access_token(self, *, aspects: AspectsNebius,
                              force_remint: bool) -> str:
        """
            Resolve a current access token.  The static token form returns
            the credential's token; the key form re-mints transparently when
            the cached token nears expiry.

            :param aspects: Behaviour control supplying the refresh margin.
            :param force_remint: When ``True``, discard any cached token.

            :returns: A bearer access-token string.
        """
        if self._uses_service_account_key is False:
            rtnval = self._credential.token
            return rtnval

        margin = aspects.token_refresh_margin_seconds
        now_ts = time.time()

        needs_mint = force_remint
        if self._access_token is None:
            needs_mint = True
        elif now_ts >= (self._access_token_expiry - margin):
            needs_mint = True

        if needs_mint is True:
            token_value, lifetime = self._mint_access_token(aspects=aspects,
                                                            now=now_ts)
            self._access_token = token_value
            self._access_token_expiry = now_ts + lifetime

        rtnval = self._access_token
        return rtnval

    def _mint_access_token(self, *, aspects: AspectsNebius,
                           now: float) -> Tuple[str, float]:
        """
            Sign a new service-account JWT and exchange it for a short-lived
            access token through the Nebius IAM token-exchange endpoint (RFC
            8693, form-encoded POST to :attr:`token_exchange_url`; nebius/api
            README, "Service Account Authentication").

            :param aspects: Behaviour control for the exchange call.
            :param now: Current epoch time used to stamp the request.

            :returns: A tuple of the minted access-token string and its
                lifetime in seconds (the response's ``expires_in``, or
                3600 when the response carries none).

            :raises: :class:`NebiusAuthenticationError` when the exchange
                fails or the response omits the access token.
        """
        credential: NebiusServiceAccountCredential = self._credential

        subject_jwt = sign_service_account_jwt(
            private_key=self._signing_key,
            service_account_id=credential.service_account_id,
            public_key_id=credential.public_key_id, now=now)

        exchange_url = self.token_exchange_url
        form = {
            "grant_type": TOKEN_EXCHANGE_GRANT_TYPE,
            "requested_token_type": TOKEN_TYPE_ACCESS_TOKEN,
            "subject_token": subject_jwt,
            "subject_token_type": TOKEN_TYPE_JWT,
        }

        send_timeouts = (aspects.connection_timeout,
                         aspects.inactivity_timeout)

        session = self._get_session(aspects)

        response: Response = session.post(
            exchange_url,
            data=form,
            headers={"Accept": "application/json"},
            timeout=send_timeouts,
            verify=self._verify_certificate,
        )

        if response.status_code not in (200, 201):
            err_msg_lines = [
                "Nebius rejected the service-account token exchange."
            ]
            err_msg_lines.append("URL: {}".format(exchange_url))
            err_msg_lines.append("STATUS: {}".format(response.status_code))
            err_msg_lines.append("RESPONSE:")
            err_msg_lines.append(response.text)
            err_msg = os.linesep.join(err_msg_lines)
            raise NebiusAuthenticationError(err_msg)

        try:
            payload = response.json()
        except ValueError:
            payload = None

        token_value = None
        if isinstance(payload, dict):
            token_value = payload.get("access_token", None)
        if not isinstance(token_value, str) or len(token_value) == 0:
            err_msg_lines = [
                "Nebius token exchange response missing 'access_token'."
            ]
            err_msg_lines.append("RESPONSE:")
            err_msg_lines.append(response.text)
            err_msg = os.linesep.join(err_msg_lines)
            raise NebiusAuthenticationError(err_msg)

        lifetime: float = _ACCESS_TOKEN_LIFETIME_SECONDS
        expires_in = payload.get("expires_in", None)
        if isinstance(expires_in, (int, float)) and not isinstance(expires_in, bool):
            if expires_in > 0:
                lifetime = float(expires_in)
        elif isinstance(expires_in, str) and expires_in.isdigit():
            if int(expires_in) > 0:
                lifetime = float(int(expires_in))

        rtnval = (token_value, lifetime)
        return rtnval

    # ------------------------------------------------------------------
    # Transport
    # ------------------------------------------------------------------

    def request(self, *, method: str, leaf: str,
                params: Optional[Dict[str, str]] = None,
                json_body: Optional[Union[Dict[str, Any], list]] = None,
                headers: Optional[Dict[str, str]] = None,
                aspects: Optional[AspectsNebius] = None) -> Response:
        """
            Issue a single REST call against the Nebius API.

            The call attaches the resolved bearer token.  With a
            service-account key, a 401 response mints a fresh token and the
            call is re-sent once when ``aspects.reauthenticate`` allows it
            (the default).  With a static access token a 401 is final.  An
            HTTP 401/403 that persists is reclassified into
            :class:`NebiusAuthenticationError`.

            A modifying call (POST/PUT/PATCH/DELETE) carries an
            ``X-Idempotency-Key`` (a fresh UUID per call, reused for the
            re-send after a 401), so the service never applies it twice
            (nebius/api README, "Idempotency").  A key the caller passes in
            ``headers`` is kept.

            The session is ``aspects.session`` when supplied, otherwise the
            one session the client owns (see :meth:`authenticate` and
            :meth:`close`).

            :param method: HTTP method to invoke.
            :param leaf: API leaf path beginning with ``/``.
            :param params: Optional query-string parameters.
            :param json_body: Optional dict/list serialized as the body.
            :param headers: Optional additional request headers.
            :param aspects: Behaviour control for the call; ``None`` uses
                the client's aspects.

            :returns: The :class:`Response` object from the call.

            :raises: :class:`SemanticError` when ``leaf`` is empty;
                :class:`NebiusAuthenticationError` on a persistent
                401/403.
        """
        if leaf is None or len(leaf) == 0:
            raise SemanticError("NebiusClient.request requires a non-empty "
                                "'leaf'.")

        aspects = self.resolve_aspects(aspects=aspects)

        send_headers: Dict[str, str] = {}
        if headers is not None:
            send_headers.update(headers)
        if str(method).upper() in _MODIFYING_METHODS and \
                IDEMPOTENCY_KEY_HEADER not in send_headers:
            send_headers[IDEMPOTENCY_KEY_HEADER] = str(uuid.uuid4())

        attempt = 0
        response: Optional[Response] = None

        while True:
            token = self._resolve_access_token(aspects=aspects,
                                               force_remint=(attempt > 0))
            session = self._get_session(aspects)
            response = self._send(method=method, leaf=leaf, params=params,
                                  json_body=json_body, headers=send_headers,
                                  session=session, aspects=aspects,
                                  token=token)

            if response.status_code != 401:
                break

            if attempt >= 1 or aspects.reauthenticate is False or \
                    self._uses_service_account_key is False:
                break

            attempt = attempt + 1

        if response.status_code in (401, 403):
            err_msg_lines = [
                "Nebius API rejected the request with an auth failure."
            ]
            if response.status_code == 401 and \
                    self._uses_service_account_key is False:
                err_msg_lines.append(
                    "The static IAM access token of the credential is "
                    "invalid or expired (access tokens are valid for 12 "
                    "hours); create a new token or configure the "
                    "service-account key (service_account_id, public_key_id, "
                    "private_key).")
            err_msg_lines.append("METHOD: {}".format(method))
            err_msg_lines.append("LEAF: {}".format(leaf))
            err_msg_lines.append("STATUS: {}".format(response.status_code))
            err_msg_lines.append("RESPONSE:")
            err_msg_lines.append(response.text)
            err_msg = os.linesep.join(err_msg_lines)
            raise NebiusAuthenticationError(err_msg)

        rtnval = response
        return rtnval

    def _send(self, *, method: str, leaf: str,
              params: Optional[Dict[str, str]],
              json_body: Optional[Union[Dict[str, Any], list]],
              headers: Optional[Dict[str, str]],
              session: Session, aspects: AspectsNebius,
              token: str) -> Response:
        """
            Perform the actual HTTP send through the supplied session.

            :param method: HTTP method to invoke.
            :param leaf: API leaf path beginning with ``/``.
            :param params: Optional query-string parameters.
            :param json_body: Optional dict/list serialized as the body.
            :param headers: Optional additional request headers.
            :param session: The session to send through.
            :param aspects: Behaviour control.
            :param token: The bearer access token to attach.

            :returns: The :class:`Response` object from the send.
        """
        call_url = self._format_call_url(leaf)
        send_timeouts = (aspects.connection_timeout,
                         aspects.inactivity_timeout)

        body_bytes: Optional[bytes] = None
        send_headers: Dict[str, str] = {
            "Authorization": "Bearer {}".format(token),
            "Accept": "application/json",
        }
        if headers is not None:
            send_headers.update(headers)

        if json_body is not None:
            body_bytes = json.dumps(json_body).encode("utf-8")
            if "Content-Type" not in send_headers:
                send_headers["Content-Type"] = "application/json"

        response: Response = session.request(
            method=method, url=call_url, params=params, data=body_bytes,
            headers=send_headers, timeout=send_timeouts,
            verify=self._verify_certificate,
        )
        rtnval = response
        return rtnval

    # ------------------------------------------------------------------
    # Operations support (consumed by NebiusTaskHandle)
    # ------------------------------------------------------------------

    def get_operation(self, *, operation_id: str,
                      aspects: Optional[AspectsNebius] = None,
                      operations_leaf: Optional[str] = None
                      ) -> NebiusOperationResult:
        """
            Fetch the current status of a long-running Nebius operation.

            :param operation_id: The Nebius operation identifier.
            :param aspects: Behaviour control for the call; ``None`` uses
                the client's aspects.
            :param operations_leaf: The operations path of the resource
                collection that started the operation (e.g.
                ``/compute/v1/instances/operations``).

            :returns: A :class:`NebiusOperationResult`.
        """
        rtnval = self._operations.get(operation_id=operation_id,
                                      operations_leaf=operations_leaf,
                                      aspects=aspects)
        return rtnval
