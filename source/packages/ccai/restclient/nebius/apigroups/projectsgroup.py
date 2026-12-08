"""
    .. module:: projectsgroup
        :platform: Darwin, Linux, Unix, Windows
        :synopsis: Module that contains the :class:`ProjectsGroup` api group
                   exposing the Nebius project-enumeration endpoint.

    .. moduleauthor:: Myron Walker <myron.walker@gmail.com>
"""

__author__ = "Myron Walker"
__copyright__ = "Copyright 2026, Code Craft AI LLC"
__credits__ = []


from typing import List, Optional

from ccai.restclient.base.restapigroup import RestApiGroup

from ccai.restclient.nebius.aspectsnebius import (
    AspectsNebius
)
from ccai.restclient.nebius.apigroups.groupsupport import list_resources
from ccai.restclient.nebius.model.nebiusproject import NebiusProject


class ProjectsGroup(RestApiGroup):
    """
        :class:`ProjectsGroup` exposes Nebius project enumeration
        (``nebius.iam.v1.ProjectService.List``,
        ``GET /iam/v1/projects?parentId=<tenant>``).  Projects are the apex
        parent-id used to anchor every other resource.
    """

    PROJECTS_LEAF = "/iam/v1/projects"
    TENANTS_LEAF = "/iam/v1/tenants"

    def list(self, *, tenant_id: Optional[str] = None,
             aspects: Optional[AspectsNebius] = None
             ) -> List[NebiusProject]:
        """
            List the projects visible to the credential.

            :param tenant_id: The tenant whose projects to list.  When
                ``None``, the tenants visible to the credential are listed
                first (``GET /iam/v1/tenants``) and the projects of each are
                collected.
            :param aspects: Behaviour control for the call; ``None`` uses
                the client's aspects.

            :returns: A list of :class:`NebiusProject` models.
        """
        tenant_ids: List[str] = []
        if tenant_id is not None and len(tenant_id) > 0:
            tenant_ids.append(tenant_id)
        else:
            tenants = list_resources(client=self.client,
                                     leaf=self.TENANTS_LEAF, params={},
                                     aspects=aspects, action="list tenants")
            for tenant in tenants:
                tenant_meta = tenant.get("metadata", None) or {}
                found_id = tenant_meta.get("id", None)
                if isinstance(found_id, str) and len(found_id) > 0:
                    tenant_ids.append(found_id)

        out: List[NebiusProject] = []
        for parent_id in tenant_ids:
            raw_items = list_resources(client=self.client,
                                       leaf=self.PROJECTS_LEAF,
                                       params={"parentId": parent_id},
                                       aspects=aspects,
                                       action="list projects")
            for entry in raw_items:
                out.append(NebiusProject.from_resource(entry))
        rtnval = out
        return rtnval
