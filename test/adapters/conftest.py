from collections.abc import Callable
from unittest import mock

import pytest

from ballista_sdk.adapters import InfrastructureAdapter
from ballista_sdk.adapters.docker_compose import DockerComposeInfrastructureAdapter
from ballista_sdk.adapters.infrastructure import ArtifactReference, ResolvedProvidedResource
from ballista_sdk.adapters.kubernetes import KubernetesAPIInfrastructureAdapter
from ballista_sdk.adapters.kubernetes.environments import KubernetesAPIEnvironment
from ballista_sdk.adapters.resources.transports import ResourceProviderTransport
from ballista_sdk.api.v1 import Bolt, Environment


@pytest.fixture(scope="session")
def postgres_bolt(fixture_bolts: Callable[[str], Bolt]) -> Bolt:
    return fixture_bolts("postgres")


@pytest.fixture(scope="session")
def resolved_postgres_database_resource(postgres_bolt: Bolt) -> ResolvedProvidedResource:
    artifact = postgres_bolt.artifacts[1]

    assert artifact.execution

    return ResolvedProvidedResource(
        artifact.execution.provides.resources[0],
        ArtifactReference(
            project_name=postgres_bolt.project, artifact_name=artifact.name, version=postgres_bolt.version
        ),
    )


@pytest.fixture(scope="session")
def pg_test_app(fixture_bolts: Callable[[str], Bolt]) -> Bolt:
    """A Bolt that requires a Postgres Database resource and service."""
    return fixture_bolts("test-app")


@pytest.fixture(scope="session")
def expected_bolts(postgres_bolt: Bolt, pg_test_app: Bolt) -> list[Bolt]:
    """Bolts that are expected to be available in environments."""

    return [postgres_bolt, pg_test_app]


@pytest.fixture(scope="session")
def environment_with_docker_compose_adapter(
    expected_bolts: list[Bolt],
) -> tuple[Environment, DockerComposeInfrastructureAdapter]:
    adapter = DockerComposeInfrastructureAdapter(_bolts=expected_bolts)
    return adapter.get_development_environment(name="test", title="Test Environment"), adapter


@pytest.fixture(scope="session")
def kubernetes_api_adapter(expected_bolts: list[Bolt]) -> KubernetesAPIInfrastructureAdapter:
    return KubernetesAPIInfrastructureAdapter(_kubeconfig_file="ballista-test.kubeconfig")


@pytest.fixture(scope="session")
def environment_with_kubernetes_api_adapter(
    kubernetes_api_adapter: KubernetesAPIInfrastructureAdapter,
) -> tuple[KubernetesAPIEnvironment, KubernetesAPIInfrastructureAdapter]:
    return kubernetes_api_adapter.get_development_environment(
        name="test", title="Test Environment"
    ), kubernetes_api_adapter


@pytest.fixture(
    params=[
        pytest.param("docker-compose", marks=[pytest.mark.unit]),
        pytest.param("kubernetes-api", marks=[pytest.mark.integration]),
    ],
    scope="session",
)
def environment_with_infrastructure_adapter(
    request,
    environment_with_docker_compose_adapter: tuple[Environment, InfrastructureAdapter],
    environment_with_kubernetes_api_adapter: tuple[Environment, InfrastructureAdapter],
) -> tuple[Environment, InfrastructureAdapter]:
    if request.param == "docker-compose":
        return environment_with_docker_compose_adapter

    else:
        return environment_with_kubernetes_api_adapter


@pytest.fixture
def mock_resource_provider_transport() -> ResourceProviderTransport:
    return mock.Mock(spec=ResourceProviderTransport, name="MockResourceProviderTransport")
