from email.policy import HTTP

try:
    from fastapi import (
        APIRouter,
        Depends,
        Query,
        Response,
        Security,
        exceptions as fastapi_exceptions,
        status as fastapi_status,
    )
    from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

    HAS_FASTAPI = True
except ImportError:
    HAS_FASTAPI = False

from collections.abc import AsyncGenerator
from typing import Annotated

from ballista_sdk.adapters.primitives import ArtifactReference
from ballista_sdk.api.v1 import Environment, EnvironmentTier, ResourceInstance

from ..exceptions import ResourceAlreadyExists, ResourceHasDependents, ResourceNotFound
from .provider import (
    ResourceAccess,
    ResourceProvider,
    ResourceProviderStatus,
    ResourceStatus,
)
from .pydantic import (
    ListResourcesResponseItem,
    ResourceProviderStatusResponse,
    ResourceStatusResponse,
    TriggersReprovisionResponse,
    WriteResourceResponse,
)


def _get_environment(environment_tier: EnvironmentTier, environment_name: str) -> Environment:
    return Environment(name=environment_name, tier=environment_tier)


DepEnvironment = Annotated[Environment, Depends(_get_environment)]


def _get_artifact_reference(artifact_project_name: str, artifact_name: str, artifact_version: str) -> ArtifactReference:
    return ArtifactReference(
        project_name=artifact_project_name,
        artifact_name=artifact_name,
        version=artifact_version,
    )


DepArtifact = Annotated[ArtifactReference, Depends(_get_artifact_reference)]


# Map a ResourceProvider to a FastAPI APIRouter implementing the Ballista Resource Provider REST API
# TODO: Update this to use PEP 747 TypeForm!
def resource_provider_to_apirouter[R: ResourceInstance](
    resource_name: str,
    resource_instance_type: type[R],
    resource_provider: ResourceProvider[R],
) -> APIRouter:
    """Creates a FastAPI APIRouter that is bound to a specific Ballista ResourceProvider."""
    # Shitty auth
    bearer = HTTPBearer()

    def get_authenticated_user(credentials: Annotated[HTTPAuthorizationCredentials, Depends(bearer)]) -> str:
        if credentials.credentials == "BALLISTA":
            return "BALLISTA"

        raise fastapi_exceptions.HTTPException(status_code=fastapi_status.HTTP_401_UNAUTHORIZED)

    # Base router for resource name plus environment info.
    provider_router = APIRouter(
        prefix=f"/{resource_name}" + "/{environment_tier}/{environment_name}",
        tags=[resource_name],
        dependencies=[Depends(get_authenticated_user)],
    )

    @provider_router.get("")
    async def get_status(environment: DepEnvironment, response: Response) -> ResourceProviderStatusResponse:
        """Get the status of the Resource Provider APIs."""
        status, message = await resource_provider.get_status(environment)

        if status != ResourceProviderStatus.AVAILABLE:
            response.status_code = fastapi_status.HTTP_503_SERVICE_UNAVAILABLE

        return ResourceProviderStatusResponse(status=status, detail=message)

    # Resource router
    resource_router = APIRouter(prefix="/{artifact_project_name}/{artifact_name}/{artifact_version}")

    @resource_router.get("/resources")
    async def list_resources(
        environment: DepEnvironment,
        artifact: DepArtifact,
        page_number: int = 1,
        page_size: int = 20,
        minimum_access: ResourceAccess = ResourceAccess.READ,
    ) -> AsyncGenerator[ListResourcesResponseItem[resource_instance_type]]:
        result = resource_provider.list_resources(
            environment,
            artifact,
            page_number=page_number,
            page_size=page_size,
            minimum_access=minimum_access,
        )

        async for list_resource, list_status, list_access, list_detail in result:
            yield ListResourcesResponseItem(
                resource=list_resource,
                status=list_status,
                access=list_access,
                detail=list_detail,
            )

    @resource_router.get("")
    async def get_resource_status(
        environment: DepEnvironment,
        artifact: DepArtifact,
        resource: Annotated[resource_instance_type, Query()],
        response: Response,
    ) -> ResourceStatusResponse:
        try:
            access, status, message = await resource_provider.get_resource_status(environment, artifact, resource)

            if status != ResourceStatus.AVAILABLE:
                response.status_code = fastapi_status.HTTP_503_SERVICE_UNAVAILABLE

        except ResourceNotFound[R] as e:
            response.status_code = fastapi_status.HTTP_404_NOT_FOUND

        return ResourceStatusResponse(status=status, access=access, detail=message)

    @resource_router.post("")
    async def provision_resource(
        environment: DepEnvironment, artifact: DepArtifact, resource: resource_instance_type
    ) -> WriteResourceResponse:
        """Provisions a new resource."""
        try:
            access, configs, secrets = await resource_provider.provision_resource(environment, artifact, resource)

            return WriteResourceResponse(access=access, configs=configs, secrets=secrets)

        except ResourceAlreadyExists as e:
            raise fastapi_exceptions.HTTPException(status_code=fastapi_status.HTTP_409_CONFLICT, detail=str(e))

    @resource_router.put("/reprovision")
    async def triggers_reprovision(
        environment: DepEnvironment, artifact: DepArtifact, resource: resource_instance_type
    ) -> TriggersReprovisionResponse:
        try:
            check = await resource_provider.triggers_reprovision(environment, artifact, resource)

            return TriggersReprovisionResponse(triggers_reprovision=check)

        except ResourceNotFound[R] as e:
            raise fastapi_exceptions.HTTPException(status_code=fastapi_status.HTTP_404_NOT_FOUND, detail=str(e))

    @resource_router.put("")
    async def update_resource(
        environment: DepEnvironment, artifact: DepArtifact, resource: resource_instance_type
    ) -> WriteResourceResponse:
        try:
            access, configs, secrets = await resource_provider.update_resource(environment, artifact, resource)

            return WriteResourceResponse(access=access, configs=configs, secrets=secrets)

        except ResourceNotFound[R] as e:
            raise fastapi_exceptions.HTTPException(status_code=fastapi_status.HTTP_404_NOT_FOUND, detail=str(e))

    @resource_router.delete("")
    async def destroy_resource(environment: DepEnvironment, artifact: DepArtifact, resource: resource_instance_type):
        try:
            access, status, message = await resource_provider.destroy_resource(environment, artifact, resource)

            return ResourceStatusResponse(status=status, access=access, detail=message)

        except ResourceNotFound[R] as e:
            raise fastapi_exceptions.HTTPException(status_code=fastapi_status.HTTP_404_NOT_FOUND, detail=str(e))

        except ResourceHasDependents[R] as e:
            raise fastapi_exceptions.HTTPException(status_code=fastapi_status.HTTP_409_CONFLICT, detail=str(e))

    provider_router.include_router(resource_router)

    return provider_router
