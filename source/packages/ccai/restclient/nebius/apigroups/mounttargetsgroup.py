"""
    .. module:: mounttargetsgroup
        :platform: Darwin, Linux, Unix, Windows
        :synopsis: Module that contains the :class:`MountTargetsGroup` api
                   group exposing the Nebius shared-filesystem mount-target
                   endpoints.

    .. moduleauthor:: Myron Walker <myron.walker@gmail.com>
"""

__author__ = "Myron Walker"
__copyright__ = "Copyright 2026, Code Craft AI LLC"
__credits__ = []


from typing import List, NoReturn, Optional

from ccai.restclient.base.restapigroup import RestApiGroup

from ccai.restclient.nebius.aspectsnebius import (
    AspectsNebius
)
from ccai.restclient.nebius.model.nebiusmounttarget import NebiusMountTarget
from ccai.restclient.nebius.specs.nebiusmounttargetspec import (
    NebiusMountTargetSpec
)


_NO_MOUNT_TARGETS = (
    "The public Nebius API has no mount-target resource (no such service in "
    "github.com/nebius/api or https://api.nebius.cloud/openapi.json).  A "
    "shared filesystem is attached to an instance "
    "(nebius.compute.v1.InstanceSpec.filesystems) and mounted in the guest by "
    "its mount tag: use client.vms.attach_filesystem(vm_id=..., "
    "filesystem_id=..., mount_tag=...)."
)


class MountTargetsGroup(RestApiGroup):
    """
        :class:`MountTargetsGroup` is kept so code written against earlier
        releases fails with an explanation.  Nebius has no mount targets: a
        filesystem is attached per instance (:meth:`VmsGroup.attach_filesystem`)
        and mounted inside the guest with
        ``mount -t virtiofs <mount_tag> <path>``.  Every method raises
        ``NotImplementedError``.
    """

    def list(self, *, filesystem_id: str,
             aspects: Optional[AspectsNebius] = None
             ) -> List[NebiusMountTarget]:
        """
            Unsupported: Nebius has no mount targets.

            :param filesystem_id: Ignored.
            :param aspects: Ignored.

            :raises: ``NotImplementedError`` always.
        """
        self._unsupported()

    def create(self, *, spec: NebiusMountTargetSpec,
               aspects: Optional[AspectsNebius] = None
               ) -> NebiusMountTarget:
        """
            Unsupported: Nebius has no mount targets; see
            :meth:`VmsGroup.attach_filesystem`.

            :param spec: Ignored.
            :param aspects: Ignored.

            :raises: ``NotImplementedError`` always.
        """
        self._unsupported()

    def delete(self, *, mount_target_id: str,
               aspects: Optional[AspectsNebius] = None) -> None:
        """
            Unsupported: Nebius has no mount targets.

            :param mount_target_id: Ignored.
            :param aspects: Ignored.

            :raises: ``NotImplementedError`` always.
        """
        self._unsupported()

    @staticmethod
    def _unsupported() -> NoReturn:
        """
            Raise the explanation.

            :raises: ``NotImplementedError`` always.
        """
        raise NotImplementedError(_NO_MOUNT_TARGETS)
