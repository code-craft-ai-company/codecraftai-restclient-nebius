"""
    .. module:: imagesgroup
        :platform: Darwin, Linux, Unix, Windows
        :synopsis: Module that contains the :class:`ImagesGroup` api group
                   exposing the Nebius image-catalog endpoint.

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
    get_resource, list_resources, raise_for_status
)
from ccai.restclient.nebius.exceptions.nebiusexceptions import NebiusApiError
from ccai.restclient.nebius.model.nebiusimage import NebiusImage


class ImagesGroup(RestApiGroup):
    """
        :class:`ImagesGroup` exposes the Nebius boot-image catalog
        (``nebius.compute.v1.ImageService``): public images of a region
        (``GET /compute/v1/images/list-public?region=``), a project's own
        images (``GET /compute/v1/images?parentId=``), one image by id, and
        the latest image of a family.
    """

    IMAGES_LEAF = "/compute/v1/images"

    def list(self, *, region: Optional[str] = None,
             project_id: Optional[str] = None,
             aspects: Optional[AspectsNebius] = None
             ) -> List[NebiusImage]:
        """
            List Nebius boot images.

            :param region: List the public images of this region (e.g.
                ``eu-north1``).
            :param project_id: List the images owned by this project.
            :param aspects: Behaviour control for the call; ``None`` uses
                the client's aspects.

            :returns: A list of :class:`NebiusImage` models carrying name,
                family, version, and architecture.

            :raises: :class:`SemanticError` unless exactly one of ``region``
                and ``project_id`` is given (Nebius has no list of every
                image).
        """
        has_region = region is not None and len(region) > 0
        has_project = project_id is not None and len(project_id) > 0
        if has_region == has_project:
            raise SemanticError(
                "ImagesGroup.list needs exactly one of 'region' (public "
                "images) or 'project_id' (project images)."
            )

        if has_region:
            leaf = self.IMAGES_LEAF + "/list-public"
            params: Dict[str, str] = {"region": region}
        else:
            leaf = self.IMAGES_LEAF
            params = {"parentId": project_id}

        raw_items = list_resources(client=self.client, leaf=leaf,
                                   params=params, aspects=aspects,
                                   action="list images")
        out: List[NebiusImage] = []
        for entry in raw_items:
            out.append(NebiusImage.from_resource(entry))
        rtnval = out
        return rtnval

    def get(self, *, image_id: str,
            aspects: Optional[AspectsNebius] = None) -> NebiusImage:
        """
            Read one image (``GET /compute/v1/images/{id}``).

            :param image_id: The Nebius image identifier.
            :param aspects: Behaviour control for the call; ``None`` uses
                the client's aspects.

            :returns: A :class:`NebiusImage`.

            :raises: :class:`SemanticError` when ``image_id`` is empty;
                :class:`NebiusApiError` when the image does not exist.
        """
        if image_id is None or len(image_id) == 0:
            raise SemanticError("'image_id' must be a non-empty string.")

        resource = get_resource(client=self.client,
                                collection_leaf=self.IMAGES_LEAF,
                                resource_id=image_id, aspects=aspects,
                                action="get image")
        if resource is None:
            raise NebiusApiError(
                "Nebius image {!r} was not found.".format(image_id),
                status=404)
        rtnval = NebiusImage.from_resource(resource)
        return rtnval

    def get_latest_by_family(self, *, family: str,
                             project_id: Optional[str] = None,
                             aspects: Optional[AspectsNebius] = None
                             ) -> NebiusImage:
        """
            Read the latest image of a family
            (``GET /compute/v1/images/get-latest-by-family``).

            :param family: The image family, e.g. ``ubuntu22.04-cuda12``.
            :param project_id: The project owning the family; ``None`` reads
                the public catalog.
            :param aspects: Behaviour control for the call; ``None`` uses
                the client's aspects.

            :returns: A :class:`NebiusImage`.

            :raises: :class:`SemanticError` when ``family`` is empty.
        """
        if family is None or len(family) == 0:
            raise SemanticError("'family' must be a non-empty string.")

        params: Dict[str, str] = {"imageFamily": family}
        if project_id is not None and len(project_id) > 0:
            params["parentId"] = project_id

        response = self.client.request(
            method="GET", leaf=self.IMAGES_LEAF + "/get-latest-by-family",
            params=params, aspects=aspects)
        raise_for_status(response=response,
                         action="get latest image by family")
        rtnval = NebiusImage.from_resource(response.json())
        return rtnval
