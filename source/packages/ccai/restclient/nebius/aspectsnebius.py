"""
    .. module:: aspectsnebius
        :platform: Darwin, Linux, Unix, Windows
        :synopsis: Module that contains the :class:`AspectsNebius` class used
                   to control behaviour of Nebius REST calls.

    .. moduleauthor:: Myron Walker <myron.walker@gmail.com>
"""

__author__ = "Myron Walker"
__copyright__ = "Copyright 2026, Code Craft AI LLC"
__credits__ = []


from typing import Callable, Optional, Tuple

import logging

from requests import Session

from ccai.restclient.base.aspectsrest import (
    ActionPattern, AspectsRest, LoggingPattern,
    DEFAULT_COMPLETION_TIMEOUT, DEFAULT_COMPLETION_INTERVAL,
    DEFAULT_CONNECTION_TIMEOUT, DEFAULT_INACTIVITY_TIMEOUT,
    DEFAULT_MONITOR_DELAY, DEFAULT_RETRY_LOGGING_INTERVAL,
    DEFAULT_LOGGING_PATTERN, DEFAULT_MUST_CONNECT,
    DEFAULT_ALLOWED_ERROR_CODES, DEFAULT_ALLOWED_CONNECTION_EXCEPTIONS,
    DEFAULT_CONNECTION_EXCEPTION_FILTER, DEFAULT_REAUTHENTICATE
)


DEFAULT_TOKEN_REFRESH_MARGIN_SECONDS = 120
DEFAULT_PAGE_SIZE = 100


class AspectsNebius(AspectsRest):
    """
        :class:`AspectsNebius` extends :class:`AspectsRest` with Nebius
        behaviour knobs — the access-token refresh margin and the default
        page size used when traversing cursor-paged list endpoints.

        The class keeps the standard REST aspects untouched; the additional
        fields are stored after the frozen-flag flip in the parent class.
        No behaviour-modifying decorators are used — all behaviour is
        carried by this aspects object.
    """

    def __init__(self, *,
                 action_pattern: ActionPattern = ActionPattern.SINGLE_CALL,
                 completion_timeout: float = DEFAULT_COMPLETION_TIMEOUT,
                 completion_interval: float = DEFAULT_COMPLETION_INTERVAL,
                 connection_timeout: float = DEFAULT_CONNECTION_TIMEOUT,
                 inactivity_timeout: float = DEFAULT_INACTIVITY_TIMEOUT,
                 monitor_delay: float = DEFAULT_MONITOR_DELAY,
                 logging_pattern: LoggingPattern = DEFAULT_LOGGING_PATTERN,
                 retry_logging_interval: int = DEFAULT_RETRY_LOGGING_INTERVAL,
                 allowed_error_codes: Tuple[int, ...] = DEFAULT_ALLOWED_ERROR_CODES,
                 allowed_connection_exceptions: Tuple[BaseException, ...] = DEFAULT_ALLOWED_CONNECTION_EXCEPTIONS,
                 must_connect: bool = DEFAULT_MUST_CONNECT,
                 logger: Optional[logging.Logger] = None,
                 session: Optional[Session] = None,
                 connection_exception_filter: Optional[Callable[[BaseException], bool]] = DEFAULT_CONNECTION_EXCEPTION_FILTER,
                 reauthenticate: bool = DEFAULT_REAUTHENTICATE,
                 token_refresh_margin_seconds: int = DEFAULT_TOKEN_REFRESH_MARGIN_SECONDS,
                 page_size: int = DEFAULT_PAGE_SIZE) -> None:
        """
            Initialize a set of Nebius REST call aspects.

            :param action_pattern: Default action pattern for calls.
            :param completion_timeout: Time in seconds to wait for completion.
            :param completion_interval: Polling interval when waiting.
            :param connection_timeout: Timeout for establishing connections.
            :param inactivity_timeout: Timeout for inactivity in seconds.
            :param monitor_delay: Delay before monitoring begins.
            :param logging_pattern: Pattern used for call logging.
            :param retry_logging_interval: Interval for retry log messages.
            :param allowed_error_codes: HTTP status codes considered success.
            :param allowed_connection_exceptions: Exceptions allowed during
                connect.
            :param must_connect: Whether a connection must be established.
            :param logger: Logger to use for messages.
            :param session: Requests session to reuse.
            :param connection_exception_filter: Predicate classifying an
                exception not listed in ``allowed_connection_exceptions`` as a
                connection failure (see :class:`AspectsRest`). The default
                accepts only connect-phase failures. It also decides which
                failed operation polls :meth:`NebiusTaskHandle.wait` repeats.
            :param reauthenticate: Whether a call answered 401 mints a new
                access token and re-sends once.
            :param token_refresh_margin_seconds: Number of seconds before
                expiry at which the access token SHALL be re-minted.
            :param page_size: Default page size used by cursor-paged
                ``list_*`` endpoints.

            :returns: ``None``.
        """
        super().__init__(action_pattern=action_pattern,
                         completion_timeout=completion_timeout,
                         completion_interval=completion_interval,
                         connection_timeout=connection_timeout,
                         inactivity_timeout=inactivity_timeout,
                         monitor_delay=monitor_delay,
                         logging_pattern=logging_pattern,
                         retry_logging_interval=retry_logging_interval,
                         allowed_error_codes=allowed_error_codes,
                         allowed_connection_exceptions=allowed_connection_exceptions,
                         must_connect=must_connect,
                         logger=logger,
                         session=session,
                         connection_exception_filter=connection_exception_filter,
                         reauthenticate=reauthenticate)

        # The parent class freezes after __init__; flip the flag, assign the
        # extra attributes, and re-freeze so the aspects stay immutable.
        object.__setattr__(self, "__frozen__", False)
        self.token_refresh_margin_seconds = token_refresh_margin_seconds
        self.page_size = page_size
        object.__setattr__(self, "__frozen__", True)
        return


DEFAULT_NEBIUS_ASPECTS = AspectsNebius()
