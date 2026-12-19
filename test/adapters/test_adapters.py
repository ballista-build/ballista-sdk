from unittest import mock

import pytest

from ballista_sdk.adapters import InfrastructureAdapter
from ballista_sdk.adapters.exceptions import ArtifactNotFound, ProvidedResourceNotFound, ProvidedServiceNotFound
from ballista_sdk.adapters.infrastructure import (
    ArtifactReference,
    ResolvedProvidedResource,
    pair_artifact_settings_with_values,
    pair_resource_settings_with_values,
    transport_resource_provider,
)
from ballista_sdk.adapters.primitives import BoundArtifactSetting, BoundResourceSetting
from ballista_sdk.adapters.resources.transports import ResourceProviderTransport, RESTResourceProviderTransport
from ballista_sdk.api.v1 import (
    Bolt,
    Environment,
    EnvironmentTier,
    ResourceAccess,
    ResourceRequirement,
    ResourceStatus,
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


async def test_transport_resource_provider(
    environment_with_infrastructure_adapter: tuple[Environment, InfrastructureAdapter],
    resolved_postgres_database_resource: ResolvedProvidedResource,
):
    environment, infrastructure_adapter = environment_with_infrastructure_adapter
    transport = await transport_resource_provider(
        infrastructure_adapter, environment, resolved_postgres_database_resource
    )

    assert isinstance(transport, RESTResourceProviderTransport)


async def test_resolve_artifact(
    environment_with_infrastructure_adapter: tuple[Environment, InfrastructureAdapter], postgres_bolt: Bolt
):
    environment, infrastructure_adapter = environment_with_infrastructure_adapter
    resolved_artifact = await infrastructure_adapter.resolve_artifact_reference(
        environment, ArtifactReference(project_name="postgres", artifact_name="server", version="18.1")
    )

    assert resolved_artifact in postgres_bolt.artifacts


async def test_resolve_artifact_not_found(
    environment_with_infrastructure_adapter: tuple[Environment, InfrastructureAdapter], subtests: pytest.Subtests
):
    environment, infrastructure_adapter = environment_with_infrastructure_adapter
    for artifact_reference in [
        ArtifactReference(project_name="other_project", artifact_name="server", version="18.1"),
        ArtifactReference(project_name="postgres", artifact_name="not_the_server", version="18.1"),
        ArtifactReference(project_name="postgres", artifact_name="server", version="18.0"),
    ]:
        with subtests.test(artifact_reference=artifact_reference), pytest.raises(ArtifactNotFound):
            await infrastructure_adapter.resolve_artifact_reference(environment, artifact_reference)


async def test_resolve_resource(environment_with_infrastructure_adapter: tuple[Environment, InfrastructureAdapter]):
    environment, infrastructure_adapter = environment_with_infrastructure_adapter
    requirement = ResourceRequirement.model_validate({"postgres": {"database": {"name": "my_database"}}})
    resolved = await infrastructure_adapter.resolve_resource_requirement(environment, requirement)

    assert resolved.provided_resource.name == "database"
    assert resolved.artifact_reference == ArtifactReference(
        project_name="postgres", artifact_name="resource-providers", version="18.1"
    )


async def test_resolve_resource_not_found(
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


async def test_resolve_service(
    environment_with_infrastructure_adapter: tuple[Environment, InfrastructureAdapter], subtests: pytest.Subtests
):
    environment, infrastructure_adapter = environment_with_infrastructure_adapter
    requirement = ServiceRequirement.model_validate({"postgres": {"server": "postgres"}})
    resolved = await infrastructure_adapter.resolve_service_requirement(environment, requirement)

    assert resolved.provided_service.name == "postgres"
    assert resolved.artifact_reference == ArtifactReference(
        project_name="postgres", artifact_name="server", version="18.1"
    )

    for requirement in [
        ServiceRequirement.model_validate({"mysql": {"server": "postgres"}}),
        ServiceRequirement.model_validate({"postgres": {"daemon": "postgres"}}),
        ServiceRequirement.model_validate({"postgres": {"server": "mysql"}}),
    ]:
        with subtests.test(requirement=requirement), pytest.raises(ProvidedServiceNotFound):
            await infrastructure_adapter.resolve_service_requirement(environment, requirement)


async def test_resolve_service_not_found(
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


async def test_list_artifacts(environment_with_infrastructure_adapter: tuple[Environment, InfrastructureAdapter]):
    environment, infrastructure_adapter = environment_with_infrastructure_adapter
    artifacts = list(await infrastructure_adapter.list_artifacts(environment))

    assert artifacts


async def test_list_bolts(environment_with_infrastructure_adapter: tuple[Environment, InfrastructureAdapter]):
    environment, infrastructure_adapter = environment_with_infrastructure_adapter
    bolts = list(await infrastructure_adapter.list_bolts(environment))

    assert bolts


async def test_list_projects(environment_with_infrastructure_adapter: tuple[Environment, InfrastructureAdapter]):
    environment, infrastructure_adapter = environment_with_infrastructure_adapter
    projects = list(await infrastructure_adapter.list_projects(environment, project_names=["postgres"]))

    assert projects

    for project in projects:
        assert project is not None
        assert project.project_name == "postgres"


async def test_list_provided_resources(
    environment_with_infrastructure_adapter: tuple[Environment, InfrastructureAdapter],
):
    environment, infrastructure_adapter = environment_with_infrastructure_adapter
    provided_resources = list(
        await infrastructure_adapter.list_provided_resources(environment, project_names=["postgres"])
    )

    assert provided_resources

    for provided_resource in provided_resources:
        assert provided_resource is not None
        assert provided_resource.provided_resource.name == "database"
        assert provided_resource.artifact_reference.project_name == "postgres"
        assert provided_resource.artifact_reference.artifact_name in {"server", "resource-providers"}
        assert provided_resource.artifact_reference.version == "18.1"


async def test_list_provided_services(
    environment_with_infrastructure_adapter: tuple[Environment, InfrastructureAdapter],
):
    environment, infrastructure_adapter = environment_with_infrastructure_adapter
    provided_services = list(
        await infrastructure_adapter.list_provided_services(environment, project_names=["postgres"])
    )

    assert provided_services

    for provided_service in provided_services:
        assert provided_service is not None
        assert provided_service.artifact_reference.project_name == "postgres"
        assert provided_service.artifact_reference.artifact_name in {"server", "resource-providers"}
        assert provided_service.artifact_reference.version == "18.1"


async def test_list_resource_requirements(
    environment_with_infrastructure_adapter: tuple[Environment, InfrastructureAdapter],
):
    environment, infrastructure_adapter = environment_with_infrastructure_adapter
    required_resources = list(
        await infrastructure_adapter.list_resource_requirements(environment, project_names=["test-app"])
    )

    assert required_resources

    for artifact_reference, provided_resource_reference, resource_status in required_resources:
        assert artifact_reference and provided_resource_reference and resource_status
        assert artifact_reference.project_name in {"test-app"}
        assert artifact_reference.artifact_name in {"api"}
        assert artifact_reference.version == "1.0.0"

        assert provided_resource_reference.project_name in {"postgres"}
        assert provided_resource_reference.resource_name in {"database"}


async def test_list_service_requirements(
    environment_with_infrastructure_adapter: tuple[Environment, InfrastructureAdapter],
):
    environment, infrastructure_adapter = environment_with_infrastructure_adapter
    required_services = list(
        await infrastructure_adapter.list_service_requirements(environment, project_names=["test-app"])
    )

    assert required_services

    for (
        artifact_reference,
        provided_service_reference,
    ) in required_services:
        assert artifact_reference and provided_service_reference
        assert artifact_reference.project_name in {"test-app"}
        assert artifact_reference.artifact_name in {"api"}
        assert artifact_reference.version == "1.0.0"

        assert provided_service_reference.project_name in {"postgres"}
        assert provided_service_reference.artifact_name in {"server"}
        assert provided_service_reference.service_name in {"postgres"}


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
    mock_resource_provider_transport: ResourceProviderTransport,
    fixture_bolt_v1: Bolt,
):
    # Setup the transport mock
    transport = mock_resource_provider_transport

    transport.get_resource_status = mock.AsyncMock()

    # Test provisioning
    transport.get_resource_status.return_value = (ResourceStatus.NOT_FOUND, ResourceAccess.NONE, None)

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
                        resolved_postgres_database_resource.provided_resource_reference,
                        resolved_postgres_database_resource.provided_resource.configs[0],
                        resource,
                        "DIFFERENT_NAME",
                    ),
                    "mine",
                ),
                (
                    BoundResourceSetting(
                        ArtifactReference("resource-provider", "dependent", "1"),
                        resolved_postgres_database_resource.provided_resource_reference,
                        resolved_postgres_database_resource.provided_resource.secrets[0],
                        resource,
                    ),
                    "dependent-user-username",
                ),
                (
                    BoundResourceSetting(
                        ArtifactReference("resource-provider", "dependent", "1"),
                        resolved_postgres_database_resource.provided_resource_reference,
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
                        resolved_postgres_database_resource.provided_resource_reference,
                        resolved_postgres_database_resource.provided_resource.configs[0],
                        resource,
                        "ALIASED_DATABASE",
                    ),
                    "testdatabase",
                ),
                (
                    BoundResourceSetting(
                        ArtifactReference("simple", "api", "1"),
                        resolved_postgres_database_resource.provided_resource_reference,
                        resolved_postgres_database_resource.provided_resource.secrets[0],
                        resource,
                    ),
                    "api-user-username",
                ),
                (
                    BoundResourceSetting(
                        ArtifactReference("simple", "api", "1"),
                        resolved_postgres_database_resource.provided_resource_reference,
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
