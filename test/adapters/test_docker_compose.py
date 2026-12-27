import pytest

from ballista_sdk.adapters.docker_compose import DockerComposeInfrastructureAdapter
from ballista_sdk.adapters.docker_compose.generation import (
    DockerComposeProject,
    DockerComposeProjectVolume,
    DockerComposeService,
    DockerComposeServiceVolume,
    _generate_resource_requirement_provider_service_name,
)
from ballista_sdk.adapters.infrastructure import resolve_artifact_requirements
from ballista_sdk.api.v1 import (
    Bolt,
    Environment,
    ExecutionParameters,
    ResourceRequirement,
)


@pytest.mark.parametrize(
    "resource_requirement, expected_name",
    [
        (
            ResourceRequirement.model_validate({"postgres": {"database": {"name": "database"}}}),
            "ballista-resource-postgres-database-database",
        ),
        (ResourceRequirement.model_validate({"project": "resource"}), "ballista-resource-project-resource"),
        (
            ResourceRequirement.model_validate({"auth": {"account": {"alias": {"key": "VALUE"}}}}),
            "ballista-resource-auth-account",
        ),
    ],
)
@pytest.mark.unit
def test_resource_requirement_provider_service_name(resource_requirement: ResourceRequirement, expected_name: str):
    name = _generate_resource_requirement_provider_service_name(resource_requirement)

    assert name == expected_name


@pytest.fixture
def simple_docker_compose_project():
    return DockerComposeProject(
        name="simple",
        networks={
            "env-test": {"internal": True, "name": "env-test"},
            "external-test.ballista.build": {"name": "external-test.ballista.build"},
        },
        services={
            "ballista-resource-postgres-database-testdatabase": DockerComposeService(
                depends_on={"postgres-resource-providers": {"condition": "service_healthy"}},
                provider={
                    "options": {
                        "artifact-name": "api",
                        "artifact-project": "simple",
                        "artifact-version": "1",
                        "resource-requirement-json": '{"postgres":{"database":{"alias":{"name":"ALIASED_DATABASE","host":"RENAMED_HOST","port":"OTHER_PORT","use_tls":"RETITLED_USE_TLS"},"name":"testdatabase"}}}',
                    },
                    "type": "ballista",
                },
            ),
            "simple-api": DockerComposeService(
                container_name="simple-api",
                depends_on={
                    "ballista-resource-postgres-database-testdatabase": {"condition": "service_healthy"},
                    "postgres-resource-providers": {"condition": "service_healthy"},
                    "postgres-server": {"condition": "service_healthy"},
                },
                deploy={
                    "resources": {
                        "limits": {"memory": "1.0g"},
                        "reservations": {"cpus": "0.25", "memory": "0.1g"},
                    }
                },
                environment={
                    "HTTP_SERVICE_HOST": "test.ballista.build",
                    "HTTP_SERVICE_PATH": "",
                    "HTTP_SERVICE_PORT": "80",
                    "HTTP_SERVICE_USE_TLS": "false",
                    "RENAMED_HOST": "postgres",
                    "OTHER_PORT": "5432",
                    "RETITLED_USE_TLS": "false",
                },
                env_file=[
                    {"format": "raw", "path": "simple-api-configs.env", "required": False},
                    {"format": "raw", "path": "simple-api-secrets.env", "required": True},
                ],
                healthcheck={
                    "start_interval": "1s",
                    "start_period": "60s",
                    "test": ["CMD-SHELL", "curl -f http://localhost:80/healthz"],
                },
                image="hello-world:latest",
                networks={
                    "env-test": {},
                    "external-test.ballista.build": {"aliases": ["test.ballista.build"]},
                },
                ports=[{"name": "http", "published": "80", "target": "80"}],
                volumes=[
                    DockerComposeServiceVolume(
                        source="simple-api-volume-a",
                        target="/var/volume-a",
                        type="volume",
                        volume={"subpath": "/custom/path"},
                    ),
                ],
            ),
        },
        volumes={
            "simple-api-volume-a": DockerComposeProjectVolume(
                driver="local", labels={"ballista.build/title": "Volume A"}, name="simple-api-volume-a"
            )
        },
    )


@pytest.fixture
def small_app_docker_compose_project() -> DockerComposeProject:
    return DockerComposeProject(
        name="small-app",
        networks={
            "env-test": {"internal": True, "name": "env-test"},
            "external-test.ballista.build": {"name": "external-test.ballista.build"},
        },
        services={
            "small-app-backend": DockerComposeService(
                container_name="small-app-backend",
                environment={
                    "API_SERVICE_HOST": "test.ballista.build",
                    "API_SERVICE_PATH": "",
                    "API_SERVICE_PORT": "8000",
                    "API_SERVICE_USE_TLS": "false",
                },
                deploy={
                    "resources": {"limits": {"memory": "1.0g"}, "reservations": {"cpus": "0.25", "memory": "0.1g"}}
                },
                image="hello-world:latest",
                networks={
                    "env-test": {},
                    "external-test.ballista.build": {"aliases": ["test.ballista.build"]},
                },
                ports=[{"name": "api", "published": "8000", "target": "8000"}],
            ),
            "small-app-ui": DockerComposeService(
                container_name="small-app-ui",
                depends_on={"small-app-backend": {"condition": "service_healthy"}},
                deploy={
                    "resources": {"limits": {"memory": "1.0g"}, "reservations": {"cpus": "0.25", "memory": "0.1g"}}
                },
                environment={
                    "HTTP_SERVICE_HOST": "test.ballista.build",
                    "HTTP_SERVICE_PATH": "",
                    "HTTP_SERVICE_PORT": "80",
                    "HTTP_SERVICE_USE_TLS": "false",
                    "ALIASED_HOST": "api",
                    "ALIASED_PATH": "",
                    "ALIASED_PORT": "8000",
                    "ALIASED_USE_TLS": "false",
                },
                image="hello-world:latest",
                networks={
                    "env-test": {},
                    "external-test.ballista.build": {"aliases": ["test.ballista.build"]},
                },
                ports=[{"name": "http", "published": "80", "target": "80"}],
            ),
        },
    )


@pytest.fixture
def resource_provider_docker_compose_project():
    return DockerComposeProject(
        name="resource-provider",
        networks={
            "env-test": {"internal": True, "name": "env-test"},
            "external-test.ballista.build": {"name": "external-test.ballista.build"},
        },
        services={
            "ballista-resource-resource-provider-resource-mine": DockerComposeService(
                depends_on={"resource-provider-resource": {"condition": "service_healthy"}},
                provider={
                    "options": {
                        "artifact-name": "dependent",
                        "artifact-project": "resource-provider",
                        "artifact-version": "1",
                        "resource-requirement-json": '{"resource-provider":{"resource":{"alias":{"name":"DIFFERENT_NAME","host":"DIFFERENT_HOST","port":"DIFFERENT_PORT","use_tls":"DIFFERENT_USE_TLS"},"name":"mine"}}}',
                    },
                    "type": "ballista",
                },
            ),
            "resource-provider-dependent": DockerComposeService(
                container_name="resource-provider-dependent",
                depends_on={
                    "ballista-resource-resource-provider-resource-mine": {"condition": "service_healthy"},
                    "postgres-server": {"condition": "service_healthy"},
                    "resource-provider-resource": {"condition": "service_healthy"},
                },
                deploy={
                    "resources": {
                        "limits": {"memory": "1.0g"},
                        "reservations": {"cpus": "0.25", "memory": "0.1g"},
                    }
                },
                environment={"DIFFERENT_HOST": "postgres", "DIFFERENT_PORT": "5432", "DIFFERENT_USE_TLS": "false"},
                env_file=[
                    {"format": "raw", "path": "resource-provider-dependent-configs.env", "required": False},
                    {"format": "raw", "path": "resource-provider-dependent-secrets.env", "required": True},
                ],
                image="hello-world:latest",
                networks={"env-test": {}},
            ),
            "resource-provider-resource": DockerComposeService(
                container_name="resource-provider-resource",
                depends_on={"postgres-server": {"condition": "service_healthy"}},
                deploy={
                    "resources": {
                        "limits": {"memory": "1.0g"},
                        "reservations": {"cpus": "0.25", "memory": "0.1g"},
                    }
                },
                environment={
                    "POSTGRES_SERVER_POSTGRES_HOST": "postgres",
                    "POSTGRES_SERVER_POSTGRES_PORT": "5432",
                    "POSTGRES_SERVER_POSTGRES_USE_TLS": "false",
                    "REST_SERVICE_HOST": "test.ballista.build",
                    "REST_SERVICE_PATH": "",
                    "REST_SERVICE_USE_TLS": "false",
                    "REST_SERVICE_PORT": "8000",
                },
                env_file=[
                    {"format": "raw", "path": "resource-provider-resource-configs.env", "required": False},
                    {"format": "raw", "path": "resource-provider-resource-secrets.env", "required": True},
                ],
                image="hello-world:latest",
                networks={
                    "env-test": {},
                    "external-test.ballista.build": {"aliases": ["test.ballista.build"]},
                },
                ports=[{"name": "rest", "published": "8000", "target": "8000"}],
            ),
        },
        volumes={},
    )


@pytest.mark.unit
async def test_generate_docker_compose(
    request,
    fixture_bolt_v1: Bolt,
    environment_with_docker_compose_adapter: tuple[Environment, DockerComposeInfrastructureAdapter],
    execution_parameters: ExecutionParameters,
):
    environment, docker_compose_adapter = environment_with_docker_compose_adapter
    bolt_name = fixture_bolt_v1.project.replace("-", "_")
    docker_compose_project = request.getfixturevalue(f"{bolt_name}_docker_compose_project")

    resource_providers, service_providers = await resolve_artifact_requirements(
        docker_compose_adapter, environment, fixture_bolt_v1
    )

    generated_docker_compose_project = docker_compose_adapter.generate_docker_compose_project_from_bolt(
        environment=environment,
        bolt=fixture_bolt_v1,
        execution_parameters=execution_parameters,
        resource_providers=resource_providers,
        service_providers=service_providers,
    )

    assert generated_docker_compose_project.model_dump() == docker_compose_project.model_dump()
