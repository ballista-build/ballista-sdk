import pytest
import yaml

from ballista_sdk.adapters.infrastructure import ArtifactReference, ResolvedProvidedResource
from ballista_sdk.api.v1 import (
    ArtifactTypeRequirement,
    Bolt,
    ComputeExecutionParameters,
    DefaultExecutionParameters,
    Environment,
    EnvironmentTier,
    ExecutionParameters,
    ExternalizedServiceParameters,
    Project,
    ScalingExecutionParameters,
    VolumeExecutionParameters,
)


@pytest.fixture(scope="session")
def project():
    return Project(name="typical", title="Typical Project")


@pytest.fixture(scope="session")
def docker_image_artifact_type_need() -> ArtifactTypeRequirement:
    return ArtifactTypeRequirement.model_validate({"docker_image": {"image": "hello-world:latest"}})


@pytest.fixture(scope="session", params=["simple", "small-app", "resource-provider"])
def bolt_yaml(request) -> dict[str, str | dict]:
    with open(f"test/fixtures/bolts/{request.param}.yaml") as f:
        return yaml.safe_load(f)


@pytest.fixture(scope="session")
def artifact_reference() -> ArtifactReference:
    return ArtifactReference(project_name="simple", artifact_name="api", version="1")


@pytest.fixture(scope="session")
def resolved_provided_resource(postgres_bolt: Bolt) -> ResolvedProvidedResource:
    artifact = postgres_bolt.artifacts[1]

    return ResolvedProvidedResource(
        artifact.execution.provides.resources[0],
        ArtifactReference(
            project_name=postgres_bolt.project, artifact_name=artifact.name, version=postgres_bolt.version
        ),
    )


@pytest.fixture(scope="session")
def environment() -> Environment:
    return Environment(name="test", tier=EnvironmentTier.DEVELOPMENT, title="Test Environment")


@pytest.fixture(scope="session")
def execution_parameters() -> ExecutionParameters:
    return ExecutionParameters(
        initial=DefaultExecutionParameters(
            compute=ComputeExecutionParameters(max_memory=1.0, min_cpu=0.25, min_memory=0.1),
            external_service=ExternalizedServiceParameters(host="test.ballista.build"),
            scaling=ScalingExecutionParameters(),
            volume=VolumeExecutionParameters(max_capacity=1.0, path="/custom/path", type="generic-storage"),
        )
    )
