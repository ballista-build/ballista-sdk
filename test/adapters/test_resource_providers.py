import asyncio
from collections.abc import AsyncIterable
from dataclasses import dataclass, field

import fastapi
import httpx2
import pytest

from ballista_sdk.adapters import ResourceProvider
from ballista_sdk.adapters.exceptions import ResourceAlreadyExists, ResourceNotFound
from ballista_sdk.adapters.infrastructure import ArtifactReference
from ballista_sdk.adapters.primitives import ProvidedResourceReference
from ballista_sdk.adapters.resources.rest import RESTResourceProviderTransport
from ballista_sdk.api.v1 import (
    Environment,
    ResourceAccess,
    ResourceInstance,
    ResourceProviderStatus,
    ResourceStatus,
    SettingValue,
)
from ballista_sdk.integrations.fastapi import resource_provider_to_apirouter

_VALID_RESOURCE_ACCESS = {ResourceAccess.READ, ResourceAccess.WRITE, ResourceAccess.OWNER}
_DESTROYABLE_STATUS = {ResourceStatus.PROVISIONING, ResourceStatus.AVAILABLE, ResourceStatus.UNHEALTHY}


@dataclass
class MockResourceProvider(ResourceProvider):
    """A mock implementation of a ResourceProvider."""

    provided_resource_ref: ProvidedResourceReference

    _resources: dict[tuple[str, str, str], tuple[ResourceAccess, ResourceStatus]] = field(
        default_factory=dict, init=False
    )

    _background_tasks: set[asyncio.Task] = field(default_factory=set, init=False)

    def _get_key(
        self, environment: Environment, artifact_ref: ArtifactReference, resource: ResourceInstance
    ) -> tuple[str, str, str]:
        return environment.name, artifact_ref.project_name, artifact_ref.artifact_name

    async def get_status(self, environment: Environment) -> tuple[ResourceProviderStatus, str | None]:
        return ResourceProviderStatus.AVAILABLE, None

    async def get_resource_status(
        self, environment: Environment, artifact_ref: ArtifactReference, resource: ResourceInstance
    ) -> tuple[ResourceAccess, ResourceStatus, str | None]:
        key = self._get_key(environment, artifact_ref, resource)

        if key in self._resources:
            access, status = self._resources[key]

            return access, status, None

        raise ResourceNotFound(artifact_ref, self.provided_resource_ref, resource)

    async def list_resources(
        self,
        environment: Environment,
        artifact_ref: ArtifactReference,
        *,
        page_number: int,
        page_size: int,
        resource: ResourceInstance | None = None,
        minimum_access: ResourceAccess = ResourceAccess.NONE,
    ) -> AsyncIterable[tuple[ResourceInstance, ResourceAccess, ResourceStatus, str | None]]:
        index = max(page_number - 1, 0) * max(page_size, 1)

        items = list(self._resources.items())[index : index + max(page_size, 1)]
        for (environment_name, artifact_project_name, artifact_name), (access, status) in items:
            if (
                environment_name == environment.name
                and artifact_project_name == artifact_ref.project_name
                and artifact_name == artifact_ref.artifact_name
            ):
                yield ResourceInstance(), access, status, None

    async def provision_resource(
        self, environment: Environment, artifact_ref: ArtifactReference, resource: ResourceInstance
    ) -> tuple[ResourceAccess, dict[str, SettingValue], dict[str, SettingValue]]:
        key = self._get_key(environment, artifact_ref, resource)
        if key in self._resources:
            raise ResourceAlreadyExists(artifact_ref, self.provided_resource_ref, resource)

        access = ResourceAccess.OWNER
        self._resources[key] = (access, ResourceStatus.PROVISIONING)

        task = asyncio.create_task(self._finish_provision(environment, artifact_ref, resource))
        self._background_tasks.add(task)
        task.add_done_callback(self._background_tasks.discard)

        return access, {}, {}

    async def update_resource(
        self, environment: Environment, artifact_ref: ArtifactReference, resource: ResourceInstance
    ) -> tuple[ResourceAccess, dict[str, SettingValue], dict[str, SettingValue]]:
        key = self._get_key(environment, artifact_ref, resource)

        if found_resource := self._resources.get(key):
            return found_resource[0], {}, {}

        raise ResourceNotFound(artifact_ref, self.provided_resource_ref, resource)

    async def triggers_reprovision(
        self, environment: Environment, artifact_ref: ArtifactReference, resource: ResourceInstance
    ) -> bool:
        key = self._get_key(environment, artifact_ref, resource)

        if key in self._resources:
            return False

        raise ResourceNotFound(artifact_ref, self.provided_resource_ref, resource)

    async def destroy_resource(
        self,
        environment: Environment,
        artifact_ref: ArtifactReference,
        resource: ResourceInstance,
        *,
        force: bool = False,
    ):
        key = self._get_key(environment, artifact_ref, resource)
        if not (found_resource := self._resources.get(key)):
            raise ResourceNotFound(artifact_ref, self.provided_resource_ref, resource)

        access, status = found_resource
        if status not in _DESTROYABLE_STATUS:
            raise ValueError()

        self._resources[key] = (access, ResourceStatus.DESTROYING)

        task = asyncio.create_task(self._finish_destroy(environment, artifact_ref, resource))
        self._background_tasks.add(task)
        task.add_done_callback(self._background_tasks.discard)

    async def _finish_provision(
        self, environment: Environment, artifact_ref: ArtifactReference, resource: ResourceInstance
    ):
        await asyncio.sleep(0.005)  # A little delay to pretend like it took time to provision
        key = self._get_key(environment, artifact_ref, resource)
        if not (found_resource := self._resources.get(key)):
            return

        access, status = found_resource
        if status == ResourceStatus.PROVISIONING:
            self._resources[key] = (access, ResourceStatus.AVAILABLE)

    async def _finish_destroy(
        self, environment: Environment, artifact_ref: ArtifactReference, resource: ResourceInstance
    ):
        await asyncio.sleep(0.005)  # A little delay to pretend like it took time to destroy
        key = self._get_key(environment, artifact_ref, resource)

        if (found_resource := self._resources.get(key)) and found_resource[1] == ResourceStatus.DESTROYING:
            del self._resources[key]


@pytest.fixture(scope="session")
def resource() -> ResourceInstance:
    return ResourceInstance.model_validate({})


@pytest.fixture
def mock_resource_provider() -> ResourceProvider[ResourceInstance]:
    return MockResourceProvider(ProvidedResourceReference("mock", "resource"))


@pytest.fixture(
    params=[
        pytest.param("mock", marks=[pytest.mark.unit]),
        pytest.param("rest-transport", marks=[pytest.mark.unit]),
    ]
)
def mock_rest_transport(request, mock_resource_provider: ResourceProvider[ResourceInstance]) -> ResourceProvider:
    if request.param == "rest-transport":
        # This wraps our MockResourceProvider through the REST transport
        app = fastapi.FastAPI()
        app.include_router(resource_provider_to_apirouter("resource", ResourceInstance, mock_resource_provider))
        client = httpx2.AsyncClient(transport=httpx2.ASGITransport(app))

        return RESTResourceProviderTransport(ProvidedResourceReference("mock", "resource"), "http://localhost", client)

    else:
        return mock_resource_provider


@pytest.fixture
def test_resource_provider(mock_rest_transport):
    return mock_rest_transport


async def _provision_resource_and_wait(
    resource_provider: ResourceProvider,
    environment: Environment,
    artifact_ref: ArtifactReference,
    resource: ResourceInstance,
) -> ResourceAccess:
    async with asyncio.timeout(1):
        access, _, _ = await resource_provider.provision_resource(environment, artifact_ref, resource)

        while True:
            await asyncio.sleep(0)

            _, status, _ = await resource_provider.get_resource_status(environment, artifact_ref, resource)
            if status == ResourceStatus.AVAILABLE:
                break

    return access


async def _destroy_resource_and_wait(
    resource_provider: ResourceProvider,
    environment: Environment,
    artifact_ref: ArtifactReference,
    resource: ResourceInstance,
):
    async with asyncio.timeout(1):
        await resource_provider.destroy_resource(environment, artifact_ref, resource)

        while True:
            await asyncio.sleep(0)

            try:
                await resource_provider.get_resource_status(environment, artifact_ref, resource)

            except ResourceNotFound:
                break


async def test_provider_status(environment: Environment, test_resource_provider: ResourceProvider):
    expected = (ResourceProviderStatus.AVAILABLE, None)

    assert await test_resource_provider.get_status(environment) == expected


async def test_resource_provision(
    artifact_ref: ArtifactReference,
    resource: ResourceInstance,
    environment: Environment,
    test_resource_provider: ResourceProvider,
):
    # Doesn't exist yet.
    with pytest.raises(ResourceNotFound):
        await test_resource_provider.get_resource_status(environment, artifact_ref, resource)

    # Should not appear in the list of resources for an Artifact
    resources = [
        r async for r in test_resource_provider.list_resources(environment, artifact_ref, page_number=1, page_size=10)
    ]
    assert len(resources) == 0, "No resources for artifact should exist"

    # Provision resource
    provisioned_access, _, _ = await test_resource_provider.provision_resource(environment, artifact_ref, resource)
    assert provisioned_access in _VALID_RESOURCE_ACCESS, "Provisioned resource access should not be NONE"

    async with asyncio.timeout(1):
        while True:
            await asyncio.sleep(0)

            # While Resource is being provisioned, status should be PROVISIONING and access should not be NONE
            access, status, _ = await test_resource_provider.get_resource_status(environment, artifact_ref, resource)
            if status == ResourceStatus.AVAILABLE:
                break

            assert status == ResourceStatus.PROVISIONING, "Resource status after provision should be PROVISIONING"
            assert access in _VALID_RESOURCE_ACCESS, "Resource access after provision should not be NONE"
            assert access == provisioned_access, "Resource accesss after provision should match provisioned access"

            if status == ResourceStatus.AVAILABLE:
                break

    # Resource should be in the list once
    resources = [
        r
        async for r in test_resource_provider.list_resources(
            environment, artifact_ref, page_number=1, page_size=10, resource=resource
        )
    ]
    list_match_count = len(resources)
    assert list_match_count < 2, "Resource listed more than once"
    assert list_match_count > 0, "Resource not listed"

    # Attempting to provision again errors
    with pytest.raises(ResourceAlreadyExists):
        await test_resource_provider.provision_resource(environment, artifact_ref, resource)


async def test_list_resources(
    artifact_ref: ArtifactReference,
    resource: ResourceInstance,
    environment: Environment,
    test_resource_provider: ResourceProvider,
):
    other_artifact_ref = ArtifactReference(project_name="other", artifact_name="artifact", version="1")

    resources = test_resource_provider.list_resources(environment, artifact_ref, page_number=1, page_size=10)
    orig_list_count = len([r async for r in resources])
    other_list_count = len(
        [
            r
            async for r in test_resource_provider.list_resources(
                environment, other_artifact_ref, page_number=1, page_size=10
            )
        ]
    )

    access = await _provision_resource_and_wait(test_resource_provider, environment, artifact_ref, resource)

    resources = [
        r async for r in test_resource_provider.list_resources(environment, artifact_ref, page_number=1, page_size=10)
    ]
    assert len(resources) > orig_list_count, "Resource list too short after provision"
    assert (resource, access, ResourceStatus.AVAILABLE, None) in resources, "Resource not in list"

    # Different page == different results
    assert [
        r async for r in test_resource_provider.list_resources(environment, artifact_ref, page_number=2, page_size=10)
    ] != resources, "Resource list page 2 same as page 1"

    # Ensure creating a new artifact doesn't contaminate others
    assert (
        len(
            [
                r
                async for r in test_resource_provider.list_resources(
                    environment, other_artifact_ref, page_number=1, page_size=10
                )
            ]
        )
        == other_list_count
    )


async def test_triggers_reprovision(
    artifact_ref: ArtifactReference,
    resource: ResourceInstance,
    environment: Environment,
    test_resource_provider: ResourceProvider,
):
    # Doesn't exist yet
    with pytest.raises(ResourceNotFound):
        await test_resource_provider.triggers_reprovision(environment, artifact_ref, resource)

    await _provision_resource_and_wait(test_resource_provider, environment, artifact_ref, resource)

    would_trigger = await test_resource_provider.triggers_reprovision(environment, artifact_ref, resource)
    assert would_trigger is False


async def test_resource_update(
    artifact_ref: ArtifactReference,
    resource: ResourceInstance,
    environment: Environment,
    test_resource_provider: ResourceProvider,
):
    # Doesn't exist, can't update.
    with pytest.raises(ResourceNotFound):
        await test_resource_provider.update_resource(environment, artifact_ref, resource)

    await _provision_resource_and_wait(test_resource_provider, environment, artifact_ref, resource)

    await test_resource_provider.update_resource(environment, artifact_ref, resource)


async def test_resource_destroy(
    artifact_ref: ArtifactReference,
    resource: ResourceInstance,
    environment: Environment,
    test_resource_provider: ResourceProvider,
):
    with pytest.raises(ResourceNotFound):
        await test_resource_provider.destroy_resource(environment, artifact_ref, resource)

    provisioned_access, _, _ = await test_resource_provider.provision_resource(environment, artifact_ref, resource)
    await test_resource_provider.destroy_resource(environment, artifact_ref, resource)

    async with asyncio.timeout(1):
        with pytest.raises(ResourceNotFound):
            while True:
                await asyncio.sleep(0)

                # While resource is being destroyed, status should be DESTROYING and access should not be NONE
                access, status, _ = await test_resource_provider.get_resource_status(
                    environment, artifact_ref, resource
                )
                assert status == ResourceStatus.DESTROYING, (
                    "Resource status immediately after destroy should be DESTROYING"
                )
                assert access in _VALID_RESOURCE_ACCESS, "Resource access immediately after destroy should not be NONE"
                assert access == provisioned_access, (
                    "Resource access immediately after destroy should match provisioned access"
                )

    resource_list = test_resource_provider.list_resources(environment, artifact_ref, page_number=1, page_size=10)
    async for list_resource, _, _, _ in resource_list:
        assert list_resource != resource
