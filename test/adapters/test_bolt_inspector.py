from ballista_sdk.adapters.inspector import BoltInspector
from ballista_sdk.adapters.primitives import (
    ArtifactReference,
    BoltReference,
    ProjectReference,
    ProvidedResourceReference,
    ProvidedServiceReference,
)
from ballista_sdk.api.v1 import Bolt


async def test_collect_required_projects(expected_bolts: list[Bolt]):
    assert {pr async for pr in BoltInspector.collect_required_projects([])} == set()

    assert {pr async for pr in BoltInspector.collect_required_projects(expected_bolts)} == {
        ProjectReference("postgres")
    }


async def test_list_artifacts(expected_bolts: list[Bolt]):
    expected = {
        ArtifactReference("postgres", "server", "18.1"),
        ArtifactReference("postgres", "resource-providers", "18.1"),
        ArtifactReference("test-app", "api", "1.0.0"),
    }
    found = {ar async for ar in BoltInspector.list_artifacts(expected_bolts)}

    assert found == expected


async def test_list_bolts(expected_bolts: list[Bolt]):
    expected = {
        BoltReference("postgres", "18.1"),
        BoltReference("test-app", "1.0.0"),
    }
    found = {ar async for ar in BoltInspector.list_bolts(expected_bolts)}

    assert found == expected


async def test_list_projects(expected_bolts: list[Bolt]):
    expected = {
        ProjectReference("postgres"),
        ProjectReference("test-app"),
    }
    found = {ar async for ar in BoltInspector.list_projects(expected_bolts)}

    assert found == expected


async def test_list_provided_resources(expected_bolts: list[Bolt]):
    expected = {"postgres.database"}

    provided_resources = BoltInspector.list_provided_resources(expected_bolts)
    found = {f"{rpr.artifact_ref.project_name}.{rpr.provided_resource.name}" async for rpr in provided_resources}

    assert found == expected


async def test_list_provided_services(expected_bolts: list[Bolt]):
    expected = {"postgres.server.postgres", "postgres.resource-providers.rest"}

    provided_services = BoltInspector.list_provided_services(expected_bolts)
    found = {
        f"{rps.artifact_ref.project_name}.{rps.artifact_ref.artifact_name}.{rps.provided_service.name}"
        async for rps in provided_services
    }

    assert found == expected


async def test_list_resource_requirements(expected_bolts: list[Bolt]):
    expected = {(ArtifactReference("test-app", "api", "1.0.0"), ProvidedResourceReference("postgres", "database"))}

    provided_resources = BoltInspector.list_resource_requirements(expected_bolts)
    found = {req async for req in provided_resources}

    assert found == expected


async def test_list_service_requirements(expected_bolts: list[Bolt]):
    expected = {
        (
            ArtifactReference("postgres", "resource-providers", "18.1"),
            ProvidedServiceReference("postgres", "server", "postgres"),
        ),
        (ArtifactReference("test-app", "api", "1.0.0"), ProvidedServiceReference("postgres", "server", "postgres")),
    }

    provided_services = BoltInspector.list_service_requirements(expected_bolts)
    found = {req async for req in provided_services}

    assert found == expected
