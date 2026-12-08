"""
    .. module:: nebiusexceptions
        :platform: Darwin, Linux, Unix, Windows
        :synopsis: Module that contains the exception types raised by the
                   Nebius interop client.

    .. moduleauthor:: Myron Walker <myron.walker@gmail.com>
"""

__author__ = "Myron Walker"
__copyright__ = "Copyright 2026, Code Craft AI LLC"
__credits__ = []


from typing import Optional


class NebiusApiError(RuntimeError):
    """
        Raised when the Nebius API answers with a non-success status (other
        than the 401/403 authentication failures) or with a success response
        whose content cannot be used.  This is a runtime condition of the
        remote service, catchable as ``Exception``; :class:`SemanticError`
        stays reserved for misuse of the client API.

        :ivar status: The HTTP status code, or ``None`` when not applicable.
        :ivar body: The response body text, or ``None``.
        :ivar code: The canonical gRPC status code from the Nebius error body
            ``{"code": ..., "message": ...}`` or from a failed operation's
            ``status.code`` (https://docs.nebius.com/rest-api/errors), or
            ``None``.
    """

    def __init__(self, message: str, *, status: Optional[int] = None,
                 body: Optional[str] = None,
                 code: Optional[int] = None) -> None:
        """
            Initialize a NebiusApiError.

            :param message: The human-readable error message.
            :param status: The HTTP status code.
            :param body: The response body text.
            :param code: The canonical gRPC status code, when known.
        """
        super().__init__(message)
        self.status: Optional[int] = status
        self.body: Optional[str] = body
        self.code: Optional[int] = code
        return


class NebiusAuthenticationError(RuntimeError):
    """
        Raised when the Nebius API rejects the supplied service-account
        credential, or when an HTTP 401/403 is reclassified from the
        transport layer.
    """


class NebiusCidrValidationError(ValueError):
    """
        Raised when a subnet CIDR is not contained within the CIDR of the
        VPC it is being created against.
    """


class NebiusAcceleratorNotAvailableError(RuntimeError):
    """
        Raised when a requested GPU platform/preset is not available in the
        chosen region; raised before the launch request is issued.
    """
