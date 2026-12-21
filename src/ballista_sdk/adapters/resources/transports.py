from collections.abc import AsyncGenerator
from dataclasses import dataclass, field
from typing import Any

import aiohttp
from aiohttp.http import HTTPStatus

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
    """Control resource lifecycle via REST API."""

    api_url: str
    """URL to implementation of REST API."""

    _aiohttp_session: aiohttp.ClientSession = field(init=False)

    def __post_init__(self):
        # TODO: Customizable auth
        self._aiohttp_session = aiohttp.ClientSession(headers={"Authorization": "Bearer BALLISTA"})

    def _environment_request(self, environment: Environment) -> str:
        return f"{self.api_url}/{environment.tier}/{environment.name}/"

    def _artifact_request(self, environment: Environment, artifact_ref: ArtifactReference) -> str:
        return f"{self._environment_request(environment)}{artifact_ref.project_name}/{artifact_ref.artifact_name}/{artifact_ref.version}"

    def _artifact_resource_request(
        self, environment: Environment, artifact_ref: ArtifactReference, resource: R
    ) -> tuple[str, dict[str, Any] | None]:
        json = resource.model_dump(mode="json", exclude={"alias"}) or None

        return self._artifact_request(environment, artifact_ref), json

    # Provider
    async def get_status(self, environment: Environment) -> tuple[ResourceProviderStatus, str | None]:
        try:
            async with self._aiohttp_session.get(url=self._environment_request(environment)) as aiohttp_response:
                response = ResourceProviderStatusResponse.model_validate_json(await aiohttp_response.read())

            return response.status, response.detail

        except aiohttp.ClientError as e:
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
            async with self._aiohttp_session.get(
                url=self._artifact_request(environment, artifact_ref),
                params=params,
            ) as aiohttp_response:
                while line := await aiohttp_response.content.readline():
                    response = ListResourcesResponseItem[R].model_validate_json(line)

                    yield (
                        response.resource,
                        response.access,
                        response.status,
                        response.detail,
                    )

        except aiohttp.ClientError as e:
            raise ProvidedResourceException(self.provided_resource_ref) from e

    async def get_resource_status(
        self,
        environment: Environment,
        artifact_ref: ArtifactReference,
        resource: R,
    ) -> tuple[ResourceAccess, ResourceStatus, str | None]:
        url, json = self._artifact_resource_request(environment, artifact_ref, resource)

        try:
            async with self._aiohttp_session.get(url=url, params=json) as aiohttp_response:
                response = ResourceStatusResponse.model_validate_json(await aiohttp_response.read())

            return response.access, response.status, response.detail

        except aiohttp.ClientResponseError as e:
            if e.status == HTTPStatus.NOT_FOUND:
                raise ResourceNotFound(artifact_ref, self.provided_resource_ref, resource)

            else:
                raise ProvidedResourceException(self.provided_resource_ref) from e

        except aiohttp.ClientError as e:
            raise ProvidedResourceException(self.provided_resource_ref) from e

    async def provision_resource(
        self,
        environment: Environment,
        artifact_ref: ArtifactReference,
        resource: R,
    ) -> tuple[ResourceAccess, dict[str, SettingValue], dict[str, SettingValue]]:
        url, json = self._artifact_resource_request(environment, artifact_ref, resource)

        try:
            async with self._aiohttp_session.post(url=url, json=json) as aiohttp_response:
                response = WriteResourceResponse.model_validate_json(await aiohttp_response.read())

            return response.access, response.configs, response.secrets

        except aiohttp.ClientResponseError as e:
            if e.status == HTTPStatus.CONFLICT:
                raise ResourceAlreadyExists(artifact_ref, self.provided_resource_ref, resource) from e

            else:
                raise ProvidedResourceException(self.provided_resource_ref) from e

        except aiohttp.ClientError as e:
            raise ProvidedResourceException(self.provided_resource_ref) from e

    async def triggers_reprovision(
        self,
        environment: Environment,
        artifact_ref: ArtifactReference,
        resource: R,
    ) -> bool:
        url, json = self._artifact_resource_request(environment, artifact_ref, resource)

        try:
            async with self._aiohttp_session.put(url=f"{url}/reprovisions", json=json) as aiohttp_response:
                response = TriggersReprovisionResponse.model_validate_json(await aiohttp_response.read())

            return response.triggers_reprovision

        except aiohttp.ClientError as e:
            raise ProvidedResourceException(self.provided_resource_ref)

    async def update_resource(
        self,
        environment: Environment,
        artifact_ref: ArtifactReference,
        resource: R,
    ) -> tuple[ResourceAccess, dict[str, SettingValue], dict[str, SettingValue]]:
        url, json = self._artifact_resource_request(environment, artifact_ref, resource)

        try:
            async with self._aiohttp_session.put(url=url, json=json) as aiohttp_response:
                response = WriteResourceResponse.model_validate_json(await aiohttp_response.read())

            return response.access, response.configs, response.secrets

        except aiohttp.ClientResponseError as e:
            if e.status == HTTPStatus.NOT_FOUND:
                raise ResourceNotFound(artifact_ref, self.provided_resource_ref, resource)

            else:
                raise ProvidedResourceException(self.provided_resource_ref) from e

        except aiohttp.ClientError as e:
            raise ProvidedResourceException(self.provided_resource_ref) from e

    async def destroy_resource(
        self,
        environment: Environment,
        artifact_ref: ArtifactReference,
        resource: R,
        *,
        force: bool = False,
    ) -> tuple[ResourceAccess, ResourceStatus, str | None]:
        url, json = self._artifact_resource_request(environment, artifact_ref, resource)

        try:
            async with self._aiohttp_session.delete(url=url, params=json) as aiohttp_response:
                response = ResourceStatusResponse.model_validate_json(await aiohttp_response.read())

            return response.access, response.status, response.detail

        except aiohttp.ClientResponseError as e:
            if e.status == HTTPStatus.NOT_FOUND:
                raise ResourceNotFound(artifact_ref, self.provided_resource_ref, resource) from e

            elif e.status == HTTPStatus.CONFLICT:
                raise ResourceHasDependents(artifact_ref, self.provided_resource_ref, resource) from e

            else:
                raise ProvidedResourceException(self.provided_resource_ref) from e

        except aiohttp.ClientError as e:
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
