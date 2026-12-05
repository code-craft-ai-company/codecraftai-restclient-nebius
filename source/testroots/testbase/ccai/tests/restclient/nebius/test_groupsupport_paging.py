"""
    .. module:: test_groupsupport_paging
        :platform: Darwin, Linux, Unix, Windows
        :synopsis: Regression tests for ``iter_pages`` cursor termination —
                   guards against the cursor-cycle infinite loop (audit
                   RC-H3).

    .. moduleauthor:: Myron Walker <myron.walker@gmail.com>
"""

__author__ = "Myron Walker"
__copyright__ = "Copyright 2026, Code Craft AI LLC"
__credits__ = []


from ccai import testbase


from typing import Any, Dict, List, Optional

from ccai.restclient.nebius.apigroups.groupsupport import iter_pages
from ccai.restclient.nebius.exceptions.nebiusexceptions import NebiusApiError


def test_iter_pages_terminates_on_empty_cursor():
    """
        An empty next-page token terminates traversal.
    """
    pages = [
        {"items": [{"id": "a"}], "next_page_token": "p2"},
        {"items": [{"id": "b"}], "next_page_token": ""},
    ]
    call_count = {"n": 0}

    def fetch_page(cursor: Optional[str]) -> Dict[str, Any]:
        index = call_count["n"]
        call_count["n"] = index + 1
        page = pages[index]
        return page

    collected: List[Dict[str, Any]] = list(iter_pages(fetch_page=fetch_page))

    assert len(collected) == 2
    return


def test_iter_pages_raises_on_cursor_cycle():
    """
        A repeated cursor token must raise :class:`NebiusApiError` rather
        than loop forever (audit RC-H3).  The repeated token comes from the
        server, so it is a remote failure and not misuse of the client
        (MYT-447, decision D36).
    """
    def fetch_page(cursor: Optional[str]) -> Dict[str, Any]:
        page = {"items": [{"id": "x"}], "next_page_token": "stuck"}
        return page

    with testbase.raises(NebiusApiError):
        list(iter_pages(fetch_page=fetch_page))
    return
