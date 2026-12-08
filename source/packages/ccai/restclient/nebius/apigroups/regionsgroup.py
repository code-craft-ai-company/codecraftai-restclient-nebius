"""
    .. module:: regionsgroup
        :platform: Darwin, Linux, Unix, Windows
        :synopsis: Module that contains the :class:`RegionsGroup` api group
                   exposing the Nebius region-enumeration endpoint.

    .. moduleauthor:: Myron Walker <myron.walker@gmail.com>
"""

__author__ = "Myron Walker"
__copyright__ = "Copyright 2026, Code Craft AI LLC"
__credits__ = []


from typing import Dict, List, Optional

from ccai.restclient.base.restapigroup import RestApiGroup

from ccai.restclient.nebius.aspectsnebius import (
    AspectsNebius
)
from ccai.restclient.nebius.model.nebiusregion import NebiusRegion


class RegionsGroup(RestApiGroup):
    """
        :class:`RegionsGroup` lists Nebius regions.

        The public Nebius API has no region service: a region is an attribute
        of a project (``nebius.iam.v1.ContainerSpec.region``).  ``list``
        therefore returns the distinct regions of the projects visible to the
        credential (see :meth:`ProjectsGroup.list`).
    """

    def list(self, *, tenant_id: Optional[str] = None,
             aspects: Optional[AspectsNebius] = None
             ) -> List[NebiusRegion]:
        """
            List the regions of the projects visible to the credential.

            :param tenant_id: Optional tenant to restrict the projects to.
            :param aspects: Behaviour control for the call; ``None`` uses
                the client's aspects.

            :returns: A list of :class:`NebiusRegion` models (``id`` and
                ``name`` are the region name, e.g. ``eu-north1``), in the
                order first seen.
        """
        projects = self.client.projects.list(tenant_id=tenant_id,
                                             aspects=aspects)
        seen: Dict[str, NebiusRegion] = {}
        for project in projects:
            region = project.region_id
            if region is None or len(region) == 0 or region in seen:
                continue
            seen[region] = NebiusRegion(id=region, name=region)
        rtnval = list(seen.values())
        return rtnval
