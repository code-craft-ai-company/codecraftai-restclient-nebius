"""
    .. module:: tagsgroup
        :platform: Darwin, Linux, Unix, Windows
        :synopsis: Module that contains the :class:`TagsGroup` api group
                   exposing the Nebius resource-labelling endpoint.

    .. moduleauthor:: Myron Walker <myron.walker@gmail.com>
"""

__author__ = "Myron Walker"
__copyright__ = "Copyright 2026, Code Craft AI LLC"
__credits__ = []


from typing import Dict, List, Optional

from ccai.errors.exceptions import SemanticError

from ccai.restclient.base.restapigroup import RestApiGroup

from ccai.restclient.nebius.aspectsnebius import (
    AspectsNebius
)
from ccai.restclient.nebius.apigroups.groupsupport import (
    get_resource, start_operation, wait_for_success
)
from ccai.restclient.nebius.exceptions.nebiusexceptions import NebiusApiError
from ccai.restclient.nebius.nebiuswire import (
    RESET_MASK_HEADER, update_body_of
)


# The Nebius collection each neutral resource type lives in.
_RESOURCE_TYPE_PATHS = {
    "vpc": "/vpc/v1/networks",
    "subnet": "/vpc/v1/subnets",
    "security_group": "/vpc/v1/security-groups",
    "disk": "/compute/v1/disks",
    "placement_group": "/compute/v1/gpu-clusters",
    "vm": "/compute/v1/instances",
    "instance": "/compute/v1/instances",
    "filesystem": "/compute/v1/filesystems",
}


def neutral_tags_to_labels(*, neutral_tags: List[Dict[str, str]]
                           ) -> Dict[str, str]:
    """
        Translate the neutral ``List[Dict[str, str]]`` tag shape into the
        Nebius labels dict.

        :param neutral_tags: A list of single-entry ``{key: value}`` dicts.

        :returns: A flat labels dict.

        :raises: :class:`SemanticError` when an entry is not a single-key
            dict or a duplicate key is detected.
    """
    labels: Dict[str, str] = {}
    for entry in neutral_tags:
        if not isinstance(entry, dict):
            raise SemanticError(
                "Neutral tag entry must be a dict; got {!r}.".format(entry)
            )
        if len(entry) != 1:
            raise SemanticError(
                "Neutral tag entry must be a single-key dict; got "
                "{!r}.".format(entry)
            )
        for key, value in entry.items():
            if key in labels:
                raise SemanticError(
                    "Duplicate tag key in neutral tag set: {!r}.".format(key)
                )
            labels[key] = value
    rtnval = labels
    return rtnval


class TagsGroup(RestApiGroup):
    """
        :class:`TagsGroup` sets the labels of a Nebius resource
        (``metadata.labels``).  Nebius has no separate labelling call: the
        resource is read, its labels replaced, and the resource written back
        with its ``Update`` (``PATCH /<group>/v1/<collection>``; nebius/api
        README, "Method Update and X-ResetMask Header").
    """

    def apply(self, *, resource_type: str, resource_id: str,
              tags: List[Dict[str, str]],
              aspects: Optional[AspectsNebius] = None) -> None:
        """
            Replace the labels of a Nebius resource with a tag set and wait
            for the update.

            :param resource_type: Neutral resource-type string (e.g.
                ``vpc``, ``subnet``, ``vm``).
            :param resource_id: The Nebius resource identifier.
            :param tags: The neutral ``List[Dict[str, str]]`` tag set; an
                empty set removes every label.
            :param aspects: Behaviour control for the call; ``None`` uses
                the client's aspects.

            :returns: ``None``.

            :raises: :class:`SemanticError` when ``resource_id`` is empty or
                ``resource_type`` is unknown; :class:`NebiusApiError` when the
                resource does not exist or the update fails.
        """
        if resource_id is None or len(resource_id) == 0:
            raise SemanticError("'resource_id' must be a non-empty string.")

        collection_leaf = _RESOURCE_TYPE_PATHS.get(resource_type, None)
        if collection_leaf is None:
            raise SemanticError(
                "Unknown Nebius resource_type {!r}; known: {}.".format(
                    resource_type,
                    ", ".join(sorted(_RESOURCE_TYPE_PATHS.keys())),
                )
            )

        labels = neutral_tags_to_labels(neutral_tags=tags)

        client = self.client
        resource = get_resource(client=client,
                                collection_leaf=collection_leaf,
                                resource_id=resource_id, aspects=aspects,
                                action="get resource for tags")
        if resource is None:
            raise NebiusApiError(
                "Nebius {} {!r} was not found.".format(resource_type,
                                                       resource_id),
                status=404)

        body = update_body_of(resource=resource, labels=labels)

        headers: Optional[Dict[str, str]] = None
        if len(labels) == 0:
            headers = {RESET_MASK_HEADER: "metadata.labels"}

        handle = start_operation(client=client, method="PATCH",
                                 leaf=collection_leaf, json_body=body,
                                 operations_leaf=collection_leaf
                                 + "/operations",
                                 aspects=aspects, action="apply tags",
                                 headers=headers)
        wait_for_success(handle=handle, aspects=aspects, action="apply tags")
        return
