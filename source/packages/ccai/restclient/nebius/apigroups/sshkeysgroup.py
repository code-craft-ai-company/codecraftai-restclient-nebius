"""
    .. module:: sshkeysgroup
        :platform: Darwin, Linux, Unix, Windows
        :synopsis: Module that contains the :class:`SshKeysGroup` api group
                   exposing the Nebius SSH-key endpoints.

    .. moduleauthor:: Myron Walker <myron.walker@gmail.com>
"""

__author__ = "Myron Walker"
__copyright__ = "Copyright 2026, Code Craft AI LLC"
__credits__ = []


import base64
import hashlib
import threading

from typing import Dict, List, Optional

from ccai.errors.exceptions import SemanticError

from ccai.restclient.base.restapigroup import RestApiGroup

from ccai.restclient.nebius.aspectsnebius import (
    AspectsNebius
)
from ccai.restclient.nebius.model.nebiussshkey import NebiusSshKey


# Prefix of the identifiers this client gives registered keys; they are not
# Nebius resource ids.
LOCAL_SSH_KEY_ID_PREFIX = "local-sshkey-"


def ssh_key_fingerprint(*, public_key: str) -> Optional[str]:
    """
        Compute the OpenSSH SHA256 fingerprint of a public key line
        (``<type> <base64 blob> [comment]``).

        :param public_key: The OpenSSH-format public key.

        :returns: ``SHA256:<base64 digest without padding>``, or ``None`` when
            the line holds no decodable key blob.
    """
    rtnval: Optional[str] = None
    parts = public_key.split()
    if len(parts) < 2:
        return rtnval
    try:
        blob = base64.b64decode(parts[1], validate=True)
    except ValueError:
        return rtnval
    digest = base64.b64encode(hashlib.sha256(blob).digest()).decode("ascii")
    rtnval = "SHA256:" + digest.rstrip("=")
    return rtnval


class SshKeysGroup(RestApiGroup):
    """
        :class:`SshKeysGroup` keeps the SSH public keys to install on VMs
        launched by this client.

        The public Nebius API has no SSH-key resource: a key reaches a VM
        only through the instance's cloud-init user data
        (``nebius.compute.v1.InstanceSpec.cloud_init_user_data``).  This group
        is therefore a registry held by the client object — nothing is sent
        to Nebius.  :meth:`VmsGroup.launch` adds the keys named by
        ``NebiusVmSpec.ssh_key_ids`` to the user data as
        ``ssh_authorized_keys``.  Keys live as long as the client object;
        another client (or process) does not see them.
    """

    def __init__(self, client) -> None:
        """
            Initialize the group with an empty registry.

            :param client: The owning :class:`NebiusClient`.

            :returns: ``None``.
        """
        super().__init__(client)
        self._keys: Dict[str, NebiusSshKey] = {}
        self._lock = threading.Lock()
        return

    def list(self, *,
             aspects: Optional[AspectsNebius] = None
             ) -> List[NebiusSshKey]:
        """
            List the keys registered with this client, in registration order.

            :param aspects: Accepted for interface compatibility; unused
                (no request is made).

            :returns: A list of :class:`NebiusSshKey` models.
        """
        with self._lock:
            rtnval = list(self._keys.values())
        return rtnval

    def find_by_name(self, *, name: str,
                     aspects: Optional[AspectsNebius] = None
                     ) -> Optional[NebiusSshKey]:
        """
            Find a registered key by name.

            :param name: The key name to match.
            :param aspects: Accepted for interface compatibility; unused.

            :returns: The matching :class:`NebiusSshKey`, or ``None``.
        """
        rtnval: Optional[NebiusSshKey] = None
        for key in self.list(aspects=aspects):
            if key.name == name:
                rtnval = key
                break
        return rtnval

    def get(self, *, key_id: str) -> Optional[NebiusSshKey]:
        """
            Return a registered key by identifier.

            :param key_id: The identifier :meth:`register` returned.

            :returns: The :class:`NebiusSshKey`, or ``None``.
        """
        with self._lock:
            rtnval = self._keys.get(key_id, None)
        return rtnval

    def register(self, *, name: str, public_key: str,
                 aspects: Optional[AspectsNebius] = None
                 ) -> NebiusSshKey:
        """
            Register an SSH key idempotently.

            An existing key of the same name is returned unchanged.  The
            identifier is derived from the name
            (``local-sshkey-<sha256(name)[:16]>``).

            :param name: The name to register the key under.
            :param public_key: The OpenSSH-format public-key line.
            :param aspects: Accepted for interface compatibility; unused.

            :returns: The registered :class:`NebiusSshKey`.

            :raises: :class:`SemanticError` when ``name`` or ``public_key``
                is empty, or ``public_key`` spans several lines.
        """
        if name is None or len(name) == 0:
            raise SemanticError("'name' must be a non-empty string.")
        if not isinstance(public_key, str) or len(public_key.strip()) == 0:
            raise SemanticError("'public_key' must be a non-empty string.")
        if "\n" in public_key.strip() or "\r" in public_key:
            raise SemanticError(
                "'public_key' must be a single OpenSSH public-key line."
            )

        key_id = LOCAL_SSH_KEY_ID_PREFIX + \
            hashlib.sha256(name.encode("utf-8")).hexdigest()[:16]

        with self._lock:
            existing = self._keys.get(key_id, None)
            if existing is not None:
                rtnval = existing
                return rtnval
            key = NebiusSshKey(id=key_id, name=name,
                               public_key=public_key.strip(),
                               fingerprint=ssh_key_fingerprint(
                                   public_key=public_key))
            self._keys[key_id] = key
        rtnval = key
        return rtnval

    def delete(self, *, key_id: str,
               aspects: Optional[AspectsNebius] = None) -> None:
        """
            Remove a key from the registry.  An unknown id is a no-op.

            :param key_id: The key identifier.
            :param aspects: Accepted for interface compatibility; unused.

            :returns: ``None``.

            :raises: :class:`SemanticError` when ``key_id`` is empty.
        """
        if key_id is None or len(key_id) == 0:
            raise SemanticError("'key_id' must be a non-empty string.")

        with self._lock:
            self._keys.pop(key_id, None)
        return
