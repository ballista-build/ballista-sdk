import asyncio
from unittest import mock

import pytest

from ballista_sdk.adapters import InfrastructureAdapter
from ballista_sdk.adapters.exceptions import (
    ArtifactNotFound,
    ProvidedResourceNotFound,
    ProvidedServiceNotFound,
    ResourceNotFound,
)
from ballista_sdk.adapters.infrastructure import (
    ArtifactReference,
    ResolvedProvidedResource,
    pair_artifact_settings_with_values,
    pair_resource_settings_with_values,
    transport_resource_provider,
)
from ballista_sdk.adapters.inspector import BoltInspector
from ballista_sdk.adapters.primitives import (
    BoltReference,
    BoundArtifactSetting,
    BoundResourceSetting,
    ProjectReference,
    ProvidedResourceReference,
)
from ballista_sdk.adapters.resources.provider import ResourceProvider
from ballista_sdk.adapters.resources.rest import RESTResourceProviderTransport
from ballista_sdk.api.v1 import (
    ArtifactType,
    Bolt,
    Environment,
    EnvironmentTier,
    ResourceAccess,
    ResourceRequirement,
    SecretRequirement,
    ServiceRequirement,
    SettingDataType,
)


def test_get_development_environment(
    environment_with_infrastructure_adapter: tuple[Environment, InfrastructureAdapter],
):
    _, infrastructure_adapter = environment_with_infrastructure_adapter
    name = "local"
    title = "Local"
    local_environment = infrastructure_adapter.get_development_environment(name, title)

    assert local_environment is not None
    assert local_environment.name == name
    assert local_environment.tier == EnvironmentTier.DEVELOPMENT
    assert local_environment.title == title


@pytest.mark.skip  # Skipping this as it takes a lot to setup
async def test_deploy(
    environment_with_infrastructure_adapter: tuple[Environment, InfrastructureAdapter], fixture_bolt_v1: Bolt
):
    environment, adapter = environment_with_infrastructure_adapter

    # Project, Bolt, and Artifact should not be present
    async with asyncio.timeout(10):
        await adapter.deploy(environment, fixture_bolt_v1, wait=True)

    # Project, Bolt, and Artifact should now be present

    await adapter.remove(environment, fixture_bolt_v1, wait=True)


async def test_transport_resource_provider(
    environment_with_infrastructure_adapter: tuple[Environment, InfrastructureAdapter],
    resolved_postgres_database_resource: ResolvedProvidedResource,
):
    environment, infrastructure_adapter = environment_with_infrastructure_adapter
    transport = await transport_resource_provider(
        infrastructure_adapter, environment, resolved_postgres_database_resource
    )

    assert isinstance(transport, RESTResourceProviderTransport)


async def test_list_artifacts(
    environment_with_infrastructure_adapter: tuple[Environment, InfrastructureAdapter], expected_bolts: list[Bolt]
):
    environment, infrastructure_adapter = environment_with_infrastructure_adapter
    artifacts = [ar async for ar in infrastructure_adapter.list_artifacts(environment)]

    artifact_count = len(artifacts)

    assert artifact_count > 0
    assert artifact_count == len([a for bolt in expected_bolts for a in bolt.artifacts if a.execution])


async def test_list_artifact_types(environment_with_infrastructure_adapter: tuple[Environment, InfrastructureAdapter]):
    environment, infrastructure_adapter = environment_with_infrastructure_adapter
    # Only DockerImage is supported right now.
    artifact_types = {at async for at in infrastructure_adapter.list_artifact_types(environment)}

    assert artifact_types == {ArtifactType(name="docker_image", title="Docker Image")}


async def test_list_bolts(
    environment_with_infrastructure_adapter: tuple[Environment, InfrastructureAdapter], expected_bolts: list[Bolt]
):
    environment, infrastructure_adapter = environment_with_infrastructure_adapter
    bolts = {br async for br in infrastructure_adapter.list_bolts(environment)}

    assert bolts == {BoltReference(b.project, b.version) for b in expected_bolts}


async def test_list_projects(
    environment_with_infrastructure_adapter: tuple[Environment, InfrastructureAdapter], expected_bolts: list[Bolt]
):
    environment, infrastructure_adapter = environment_with_infrastructure_adapter
    projects = {pr async for pr in infrastructure_adapter.list_projects(environment)}

    assert projects == {ProjectReference(bolt.project) for bolt in expected_bolts}


async def test_list_provided_resources(
    environment_with_infrastructure_adapter: tuple[Environment, InfrastructureAdapter],
    expected_bolts: list[Bolt],
    subtests: pytest.Subtests,
):
    environment, infrastructure_adapter = environment_with_infrastructure_adapter

    filters = [(None, None, None)]
    for bolt in expected_bolts:
        filters.append(([bolt.project], None, None))

        for artifact in bolt.artifacts:
            filters.append((None, [artifact.name], None))
            filters.append(([bolt.project], [artifact.name], None))

            if not artifact.execution:
                continue

            for resource in artifact.execution.provides.resources:
                filters.append((None, None, [resource.name]))
                filters.append((None, [artifact.name], [resource.name]))
                filters.append(([bolt.project], [artifact.name], [resource.name]))

    for project_names, artifact_names, resource_names in filters:
        with subtests.test(project_names=project_names, artifact_names=artifact_names, resource_names=resource_names):
            expected_provided_resources = {
                rpr.artifact_ref: rpr.provided_resource
                async for rpr in BoltInspector.list_provided_resources(
                    expected_bolts,
                    project_names=project_names,
                    artifact_names=artifact_names,
                    resource_names=resource_names,
                )
            }
            provided_resources = {
                rpr.artifact_ref: rpr.provided_resource
                async for rpr in infrastructure_adapter.list_provided_resources(
                    environment,
                    project_names=project_names,
                    artifact_names=artifact_names,
                    resource_names=resource_names,
                )
            }

            assert provided_resources == expected_provided_resources


async def test_list_provided_services(
    environment_with_infrastructure_adapter: tuple[Environment, InfrastructureAdapter],
    expected_bolts: list[Bolt],
    subtests: pytest.Subtests,
):
    environment, infrastructure_adapter = environment_with_infrastructure_adapter

    filters = [(None, None, None)]
    for bolt in expected_bolts:
        filters.append(([bolt.project], None, None))

        for artifact in bolt.artifacts:
            filters.append((None, [artifact.name], None))
            filters.append(([bolt.project], [artifact.name], None))

            if not artifact.execution:
                continue

            for service in artifact.execution.provides.services:
                filters.append((None, None, [service.name]))
                filters.append((None, [artifact.name], [service.name]))
                filters.append(([bolt.project], [artifact.name], [service.name]))

    for project_names, artifact_names, service_names in filters:
        with subtests.test(project_names=project_names, artifact_names=artifact_names, service_names=service_names):
            expected_provided_services = {
                rps.artifact_ref: rps.provided_service
                async for rps in BoltInspector.list_provided_services(
                    expected_bolts,
                    project_names=project_names,
                    artifact_names=artifact_names,
                    service_names=service_names,
                )
            }

            provided_services = {
                rps.artifact_ref: rps.provided_service
                async for rps in infrastructure_adapter.list_provided_services(
                    environment, project_names=project_names, artifact_names=artifact_names, service_names=service_names
                )
            }

            assert provided_services == expected_provided_services


async def test_list_resource_requirements(
    environment_with_infrastructure_adapter: tuple[Environment, InfrastructureAdapter],
    expected_bolts: list[Bolt],
    subtests: pytest.Subtests,
):
    environment, infrastructure_adapter = environment_with_infrastructure_adapter

    filters = [(None, None, None)]
    for bolt in expected_bolts:
        filters.append(([bolt.project], None, None))

        for artifact in bolt.artifacts:
            filters.append((None, [artifact.name], None))
            filters.append(([bolt.project], [artifact.name], None))

            if not artifact.execution:
                continue

            for resource in artifact.execution.provides.resources:
                filters.append((None, None, [resource.name]))
                filters.append((None, [artifact.name], [resource.name]))
                filters.append(([bolt.project], [artifact.name], [resource.name]))

    for project_names, artifact_names, resource_names in filters:
        with subtests.test(project_names=project_names, artifact_names=artifact_names, resource_names=resource_names):
            expected_provided_resources = {
                req
                async for req in BoltInspector.list_resource_requirements(
                    expected_bolts,
                    project_names=project_names,
                    artifact_names=artifact_names,
                    resource_names=resource_names,
                )
            }
            provided_resources = {
                req
                async for req in infrastructure_adapter.list_resource_requirements(
                    environment,
                    project_names=project_names,
                    artifact_names=artifact_names,
                    resource_names=resource_names,
                )
            }

            assert provided_resources == expected_provided_resources


async def test_list_service_requirements(
    environment_with_infrastructure_adapter: tuple[Environment, InfrastructureAdapter],
    expected_bolts: list[Bolt],
    subtests: pytest.Subtests,
):
    environment, infrastructure_adapter = environment_with_infrastructure_adapter

    filters = [(None, None, None)]
    for bolt in expected_bolts:
        filters.append(([bolt.project], None, None))

        for artifact in bolt.artifacts:
            filters.append((None, [artifact.name], None))
            filters.append(([bolt.project], [artifact.name], None))

            if not artifact.execution:
                continue

            for service in artifact.execution.provides.services:
                filters.append((None, None, [service.name]))
                filters.append((None, [artifact.name], [service.name]))
                filters.append(([bolt.project], [artifact.name], [service.name]))

    for project_names, artifact_names, service_names in filters:
        with subtests.test(project_names=project_names, artifact_names=artifact_names, service_names=service_names):
            expected_provided_services = {
                req
                async for req in BoltInspector.list_service_requirements(
                    expected_bolts,
                    project_names=project_names,
                    artifact_names=artifact_names,
                    service_names=service_names,
                )
            }

            provided_services = {
                req
                async for req in infrastructure_adapter.list_service_requirements(
                    environment, project_names=project_names, artifact_names=artifact_names, service_names=service_names
                )
            }

            assert provided_services == expected_provided_services


async def test_resolve_artifact_reference(
    environment_with_infrastructure_adapter: tuple[Environment, InfrastructureAdapter], postgres_bolt: Bolt
):
    environment, infrastructure_adapter = environment_with_infrastructure_adapter
    resolved_artifact = await infrastructure_adapter.resolve_artifact_reference(
        environment, ArtifactReference(project_name="postgres", artifact_name="server", version="18.1")
    )

    assert resolved_artifact in postgres_bolt.artifacts


async def test_resolve_artifact_reference_not_found(
    environment_with_infrastructure_adapter: tuple[Environment, InfrastructureAdapter], subtests: pytest.Subtests
):
    environment, infrastructure_adapter = environment_with_infrastructure_adapter
    for artifact_ref in [
        ArtifactReference(project_name="other_project", artifact_name="server", version="18.1"),
        ArtifactReference(project_name="postgres", artifact_name="not_the_server", version="18.1"),
        ArtifactReference(project_name="postgres", artifact_name="server", version="18.0"),
    ]:
        with subtests.test(artifact_ref=artifact_ref), pytest.raises(ArtifactNotFound):
            await infrastructure_adapter.resolve_artifact_reference(environment, artifact_ref)


async def test_resolve_bolt_reference(
    environment_with_infrastructure_adapter: tuple[Environment, InfrastructureAdapter],
    expected_bolts: list[Bolt],
    subtests: pytest.Subtests,
):
    environment, infrastructure_adapter = environment_with_infrastructure_adapter
    for expected_bolt in expected_bolts:
        bolt_reference = BoltReference(project_name=expected_bolt.project, version=expected_bolt.version)
        with subtests.test(bolt_reference=bolt_reference):
            bolt = await infrastructure_adapter.resolve_bolt_reference(environment, bolt_reference)

            # Do some roundabout assertions here, as the Kubernetes adapter is not guaranteeing the exact order Bolt YAML.
            assert expected_bolt.project == bolt.project
            assert expected_bolt.version == bolt.version

            for artifact in expected_bolt.artifacts:
                assert artifact in bolt.artifacts

            for artifact in bolt.artifacts:
                assert artifact in expected_bolt.artifacts


async def test_resolve_resource_requirement(
    environment_with_infrastructure_adapter: tuple[Environment, InfrastructureAdapter],
):
    environment, infrastructure_adapter = environment_with_infrastructure_adapter
    requirement = ResourceRequirement.model_validate({"postgres": {"database": {"name": "my_database"}}})
    resolved = await infrastructure_adapter.resolve_resource_requirement(environment, requirement)

    assert resolved.provided_resource.name == "database"
    assert resolved.artifact_ref == ArtifactReference(
        project_name="postgres", artifact_name="resource-providers", version="18.1"
    )


async def test_resolve_resource_requirement_not_found(
    environment_with_infrastructure_adapter: tuple[Environment, InfrastructureAdapter],
    subtests: pytest.Subtests,
):
    environment, infrastructure_adapter = environment_with_infrastructure_adapter
    for requirement in [
        ResourceRequirement.model_validate({"mysql": {"database": {"name": "my_database"}}}),
        ResourceRequirement.model_validate({"postgres": {"name": {"database": "my_name"}}}),
    ]:
        with subtests.test(requirement=requirement), pytest.raises(ProvidedResourceNotFound):
            await infrastructure_adapter.resolve_resource_requirement(environment, requirement)


async def test_resolve_service_requirement(
    environment_with_infrastructure_adapter: tuple[Environment, InfrastructureAdapter], subtests: pytest.Subtests
):
    environment, infrastructure_adapter = environment_with_infrastructure_adapter
    requirement = ServiceRequirement.model_validate({"postgres": {"server": "postgres"}})
    resolved = await infrastructure_adapter.resolve_service_requirement(environment, requirement)

    assert resolved.provided_service.name == "postgres"
    assert resolved.artifact_ref == ArtifactReference(project_name="postgres", artifact_name="server", version="18.1")

    for requirement in [
        ServiceRequirement.model_validate({"mysql": {"server": "postgres"}}),
        ServiceRequirement.model_validate({"postgres": {"daemon": "postgres"}}),
        ServiceRequirement.model_validate({"postgres": {"server": "mysql"}}),
    ]:
        with subtests.test(requirement=requirement), pytest.raises(ProvidedServiceNotFound):
            await infrastructure_adapter.resolve_service_requirement(environment, requirement)


async def test_resolve_service_requirement_not_found(
    environment_with_infrastructure_adapter: tuple[Environment, InfrastructureAdapter], subtests: pytest.Subtests
):
    environment, infrastructure_adapter = environment_with_infrastructure_adapter
    for requirement in [
        ServiceRequirement.model_validate({"mysql": {"server": "postgres"}}),
        ServiceRequirement.model_validate({"postgres": {"daemon": "postgres"}}),
        ServiceRequirement.model_validate({"postgres": {"server": "mysql"}}),
    ]:
        with subtests.test(requirement=requirement), pytest.raises(ProvidedServiceNotFound):
            await infrastructure_adapter.resolve_service_requirement(environment, requirement)


@pytest.mark.unit
async def test_pair_artifact_settings(fixture_bolt_v1: Bolt):
    expected = {
        "resource-provider": {
            "dependent": [],
            "resource": [
                (
                    BoundArtifactSetting(
                        ArtifactReference("resource-provider", "resource", "1"),
                        SecretRequirement(
                            name="test-bool",
                            description="Test bool and linked secret.",
                            title="Test Bool",
                            type=SettingDataType.BOOL,
                        ),
                    ),
                    False,
                )
            ],
        },
        "simple": {
            "api": [
                (
                    BoundArtifactSetting(
                        ArtifactReference("simple", "api", "1"),
                        SecretRequirement(name="secret-a", type=SettingDataType.STRING),
                    ),
                    "",
                )
            ]
        },
        "small-app": {"backend": [], "ui": []},
    }.get(fixture_bolt_v1.project)

    artifact_settings = {
        artifact.name: await pair_artifact_settings_with_values(fixture_bolt_v1, artifact)
        for artifact in fixture_bolt_v1.artifacts
    }

    assert artifact_settings == expected


@pytest.mark.unit
async def test_pair_resource_settings(
    environment: Environment,
    resolved_postgres_database_resource: ResolvedProvidedResource,
    fixture_bolt_v1: Bolt,
):
    # Setup the transport mock
    transport = mock.Mock(spec=ResourceProvider, name="MockResourceProvider")

    transport.get_resource_status = mock.AsyncMock()

    # Test provisioning
    def _get_resource_status(environment, artifact_ref, resource):
        raise ResourceNotFound(artifact_ref, ProvidedResourceReference("project", "resource"), resource)

    transport.get_resource_status.side_effect = _get_resource_status

    if fixture_bolt_v1.project == "resource-provider":
        artifact = fixture_bolt_v1.artifacts[1]
        assert artifact.execution

        requirement = artifact.execution.requires.resources[0]
        resource = requirement.resource_instance

        transport.provision_resource.return_value = (
            ResourceAccess.OWNER,
            {"name": "mine"},
            {"username": "dependent-user-username", "password": "dependent-user-password"},
        )

        expected = {
            "resource": [],
            "dependent": [
                (
                    BoundResourceSetting(
                        ArtifactReference("resource-provider", "dependent", "1"),
                        resolved_postgres_database_resource.provided_resource_ref,
                        resolved_postgres_database_resource.provided_resource.configs[0],
                        resource,
                        "DIFFERENT_NAME",
                    ),
                    "mine",
                ),
                (
                    BoundResourceSetting(
                        ArtifactReference("resource-provider", "dependent", "1"),
                        resolved_postgres_database_resource.provided_resource_ref,
                        resolved_postgres_database_resource.provided_resource.secrets[0],
                        resource,
                    ),
                    "dependent-user-username",
                ),
                (
                    BoundResourceSetting(
                        ArtifactReference("resource-provider", "dependent", "1"),
                        resolved_postgres_database_resource.provided_resource_ref,
                        resolved_postgres_database_resource.provided_resource.secrets[1],
                        resource,
                    ),
                    "dependent-user-password",
                ),
            ],
        }
    elif fixture_bolt_v1.project == "simple":
        artifact = fixture_bolt_v1.artifacts[0]
        assert artifact.execution

        requirement = artifact.execution.requires.resources[0]
        resource = requirement.resource_instance

        transport.provision_resource.return_value = (
            ResourceAccess.OWNER,
            {"name": "testdatabase"},
            {"username": "api-user-username", "password": "api-user-password"},
        )

        expected = {
            "api": [
                (
                    BoundResourceSetting(
                        ArtifactReference("simple", "api", "1"),
                        resolved_postgres_database_resource.provided_resource_ref,
                        resolved_postgres_database_resource.provided_resource.configs[0],
                        resource,
                        "ALIASED_DATABASE",
                    ),
                    "testdatabase",
                ),
                (
                    BoundResourceSetting(
                        ArtifactReference("simple", "api", "1"),
                        resolved_postgres_database_resource.provided_resource_ref,
                        resolved_postgres_database_resource.provided_resource.secrets[0],
                        resource,
                    ),
                    "api-user-username",
                ),
                (
                    BoundResourceSetting(
                        ArtifactReference("simple", "api", "1"),
                        resolved_postgres_database_resource.provided_resource_ref,
                        resolved_postgres_database_resource.provided_resource.secrets[1],
                        resource,
                    ),
                    "api-user-password",
                ),
            ]
        }
    elif fixture_bolt_v1.project == "small-app":
        expected = {"backend": [], "ui": []}
    else:
        expected = {}

    resource_settings: dict[str, list] = {}
    for artifact in fixture_bolt_v1.artifacts:
        assert artifact.execution

        resource_settings.setdefault(artifact.name, [])
        for resource_requirement in artifact.execution.requires.resources:
            resource_settings[artifact.name].extend(
                await pair_resource_settings_with_values(
                    transport,
                    environment,
                    ArtifactReference(fixture_bolt_v1.project, artifact.name, fixture_bolt_v1.version),
                    resolved_postgres_database_resource,
                    resource_requirement,
                )
            )

    assert resource_settings == expected
