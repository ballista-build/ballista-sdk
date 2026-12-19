from collections.abc import Callable

import pytest
import yaml

from ballista_sdk.adapters.infrastructure import ArtifactReference
from ballista_sdk.adapters.resources.transports import ResourceProviderTransport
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
from ballista_sdk.bolts.v1 import BoltV1Factory


@pytest.fixture(scope="session")
def project():
    return Project(name="typical", title="Typical Project")


@pytest.fixture(scope="session")
def docker_image_artifact_type_need() -> ArtifactTypeRequirement:
    return ArtifactTypeRequirement.model_validate({"docker_image": {"image": "hello-world:latest"}})


@pytest.fixture(scope="session")
def fixture_bolts() -> Callable[[str], Bolt]:
    def _inner(name: str) -> Bolt:
        with open(f"test/fixtures/bolts/{name}.yaml") as f:
            bolt_yaml = yaml.safe_load(f)

        factory = BoltV1Factory()
        return factory.get_bolt(bolt_yaml)

    return _inner


@pytest.fixture(scope="session", params=["simple", "small-app", "resource-provider"])
def fixture_bolt_v1(request, fixture_bolts: Callable[[str], Bolt]) -> Bolt:
    return fixture_bolts(request.param)


@pytest.fixture(scope="session")
def artifact_reference() -> ArtifactReference:
    return ArtifactReference(project_name="simple", artifact_name="api", version="1")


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
