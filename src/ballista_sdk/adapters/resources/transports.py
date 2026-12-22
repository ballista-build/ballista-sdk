from collections.abc import AsyncGenerator
from dataclasses import dataclass, field
from typing import Any

import httpx2
from httpx2 import codes as httpx2_status_codes

from ballista_sdk.adapters.exceptions import (
    ProvidedResourceException,
    ProvidedResourceNotFound,
    ResourceAlreadyExists,
    ResourceHasDependents,
    ResourceNotFound,
)
from ballista_sdk.adapters.primitives import ProvidedResourceReference

from .provider import (
    ArtifactReference,
    Environment,
    ResourceAccess,
    ResourceInstance,
    ResourceProvider,
    ResourceProviderStatus,
    ResourceStatus,
    SettingValue,
)
from .pydantic import (
    ListResourcesResponseItem,
    ResourceProviderStatusResponse,
    ResourceStatusResponse,
    TriggersReprovisionResponse,
    WriteResourceResponse,
)


@dataclass
class ResourceProviderTransport[R: ResourceInstance = ResourceInstance](ResourceProvider[R]):
    """Message transport to a remote `ResourceProvider` implementation.

    Translates the `ResourceProvider` interface into remote calls, allowing an `InfrastructureAdapter` to communicate with a `ResourceProvider`.
    """

    provided_resource_ref: ProvidedResourceReference


@dataclass
class ExecResourceProviderTransport[R: ResourceInstance = ResourceInstance](ResourceProviderTransport[R]):
    """Control resource lifecycle via command execution."""

    pass


@dataclass
class RESTResourceProviderTransport[R: ResourceInstance = ResourceInstance](ResourceProviderTransport[R]):
    """Control resource lifecycle via REST API.

    Matches up with a corresponding FastAPI APIRouter.
    """

    api_url: str
    """URL to implementation of REST API. Expects no trailing slash."""

    _client: httpx2.AsyncClient = field(default_factory=httpx2.AsyncClient)

    def __post_init__(self):
        # TODO: Customizable auth
        self._client.headers["Authorization"] = "Bearer BALLISTA"

    def _environment_request(self, environment: Environment) -> str:
        return f"{self.api_url}/{self.provided_resource_ref.resource_name}/{environment.tier}/{environment.name}/"

    def _artifact_request(self, environment: Environment, artifact_ref: ArtifactReference) -> str:
        return f"{self._environment_request(environment)}{artifact_ref.project_name}/{artifact_ref.artifact_name}/{artifact_ref.version}"

    def _artifact_resource_request(
        self, environment: Environment, artifact_ref: ArtifactReference, resource: R
    ) -> tuple[str, dict[str, Any] | None]:
        url = self._artifact_request(environment, artifact_ref)

        return url, resource.model_dump(mode="json", exclude={"alias"})

    # Provider
    async def get_status(self, environment: Environment) -> tuple[ResourceProviderStatus, str | None]:
        try:
            r = await self._client.get(url=self._environment_request(environment))
            response = ResourceProviderStatusResponse.model_validate_json(await r.aread())

            return response.status, response.detail

        except httpx2.HTTPError as e:
            raise ProvidedResourceException(self.provided_resource_ref) from e

    # Resource
    async def list_resources(
        self,
        environment: Environment,
        artifact_ref: ArtifactReference,
        *,
        page_number: int,
        page_size: int,
        resource: R | None = None,
        minimum_access: ResourceAccess = ResourceAccess.NONE,
    ) -> AsyncGenerator[tuple[R, ResourceAccess, ResourceStatus, str | None]]:
        params = {"page_number": page_number, "page_size": page_size}

        try:
            async with self._client.stream(
                "GET", url=f"{self._artifact_request(environment, artifact_ref)}/resources", params=params
            ) as r:
                r.raise_for_status()
                async for line in r.aiter_lines():
                    response = ListResourcesResponseItem[R].model_validate_json(line)

                    yield (
                        response.resource,
                        response.access,
                        response.status,
                        response.detail,
                    )

        except httpx2.HTTPError as e:
            raise ProvidedResourceException(self.provided_resource_ref) from e

    async def get_resource_status(
        self,
        environment: Environment,
        artifact_ref: ArtifactReference,
        resource: R,
    ) -> tuple[ResourceAccess, ResourceStatus, str | None]:
        url, json = self._artifact_resource_request(environment, artifact_ref, resource)

        try:
            r = await self._client.get(url=url, params=json)
            r.raise_for_status()
            response = ResourceStatusResponse.model_validate_json(await r.aread())

            return response.access, response.status, response.detail

        except httpx2.HTTPStatusError as e:
            if e.response.status_code == httpx2_status_codes.NOT_FOUND:
                raise ResourceNotFound(artifact_ref, self.provided_resource_ref, resource)

            else:
                raise ProvidedResourceException(self.provided_resource_ref) from e

        except httpx2.HTTPError as e:
            raise ProvidedResourceException(self.provided_resource_ref) from e

    async def provision_resource(
        self,
        environment: Environment,
        artifact_ref: ArtifactReference,
        resource: R,
    ) -> tuple[ResourceAccess, dict[str, SettingValue], dict[str, SettingValue]]:
        url, json = self._artifact_resource_request(environment, artifact_ref, resource)

        try:
            r = await self._client.post(url=url, json=json)
            r.raise_for_status()
            response = WriteResourceResponse.model_validate_json(await r.aread())

            return response.access, response.configs, response.secrets

        except httpx2.HTTPStatusError as e:
            if e.response.status_code == httpx2_status_codes.CONFLICT:
                raise ResourceAlreadyExists(artifact_ref, self.provided_resource_ref, resource)

            else:
                raise ProvidedResourceException(self.provided_resource_ref) from e

        except httpx2.HTTPError as e:
            raise ProvidedResourceException(self.provided_resource_ref) from e

    async def triggers_reprovision(
        self,
        environment: Environment,
        artifact_ref: ArtifactReference,
        resource: R,
    ) -> bool:
        url, json = self._artifact_resource_request(environment, artifact_ref, resource)

        try:
            r = await self._client.put(url=f"{url}/reprovision", json=json)
            r.raise_for_status()
            response = TriggersReprovisionResponse.model_validate_json(await r.aread())

            return response.triggers_reprovision

        except httpx2.HTTPError as e:
            raise ProvidedResourceException(self.provided_resource_ref)

    async def update_resource(
        self,
        environment: Environment,
        artifact_ref: ArtifactReference,
        resource: R,
    ) -> tuple[ResourceAccess, dict[str, SettingValue], dict[str, SettingValue]]:
        url, json = self._artifact_resource_request(environment, artifact_ref, resource)

        try:
            r = await self._client.put(url=url, json=json)
            r.raise_for_status()
            response = WriteResourceResponse.model_validate_json(await r.aread())

            return response.access, response.configs, response.secrets

        except httpx2.HTTPStatusError as e:
            if e.response.status_code == httpx2_status_codes.NOT_FOUND:
                raise ResourceNotFound(artifact_ref, self.provided_resource_ref, resource)

            else:
                raise ProvidedResourceException(self.provided_resource_ref) from e

        except httpx2.HTTPError as e:
            raise ProvidedResourceException(self.provided_resource_ref) from e

    async def destroy_resource(
        self,
        environment: Environment,
        artifact_ref: ArtifactReference,
        resource: R,
        *,
        force: bool = False,
    ):
        url, json = self._artifact_resource_request(environment, artifact_ref, resource)

        try:
            r = await self._client.delete(url=url, params=json)
            r.raise_for_status()

        except httpx2.HTTPStatusError as e:
            if e.response.status_code == httpx2_status_codes.NOT_FOUND:
                raise ResourceNotFound(artifact_ref, self.provided_resource_ref, resource)

            elif e.response.status_code == httpx2_status_codes.CONFLICT:
                raise ResourceAlreadyExists(artifact_ref, self.provided_resource_ref, resource)

            else:
                raise ProvidedResourceException(self.provided_resource_ref) from e

        except httpx2.HTTPError as e:
            raise ProvidedResourceException(self.provided_resource_ref) from e


class GRPCResourceProviderTransport[R: ResourceInstance](ResourceProviderTransport[R]):
    """Control resource lifecycle via GRPC."""

    pass


class TCPResourceProviderTransport[R: ResourceInstance](ResourceProviderTransport[R]):
    """Control resource lifecycle via TCP socket."""

    pass


class QueueResourceProviderTransport[R: ResourceInstance](ResourceProviderTransport[R]):
    """Control resource lifecycle via message queue."""

    pass
