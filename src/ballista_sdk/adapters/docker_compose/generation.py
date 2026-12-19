from dataclasses import dataclass
from typing import Any, Literal

from pydantic import BaseModel

from ballista_sdk.adapters.primitives import (
    ArtifactReference,
    ProvidedResourceReference,
    ProvidedServiceReference,
    ResolvedProvidedResource,
    ResolvedProvidedService,
)
from ballista_sdk.api.v1 import (
    Artifact,
    ArtifactExecution,
    ArtifactExecutionParameters,
    Bolt,
    Environment,
    ExecutionParameters,
    HealthcheckProbe,
    ProvidedService,
    ServiceRequirement,
    Setting,
)


class DockerComposeServiceVolume(BaseModel):
    source: str | None = None
    target: str
    tmpfs: dict | None = None
    type: Literal["bind", "volume", "tmpfs", "npipe"]
    volume: dict | None = None


class DockerComposeService(BaseModel):
    build: dict[str, Any] = {}
    configs: list[str] = []
    container_name: str | None = None
    depends_on: dict[str, dict[str, str]] = {}
    deploy: dict[str, Any] = {}
    develop: dict[str, Any] = {}
    environment: dict[str, str] = {}
    env_file: list[dict] = []
    extra_hosts: dict[str, str] = {}
    healthcheck: dict[str, Any] = {}
    image: str | None = None
    networks: dict[str, dict] = {}
    provider: dict[str, Any] = {}
    ports: list[dict[str, Any]] = []
    secrets: list[str] = []
    volumes: list[DockerComposeServiceVolume] = []


class DockerComposeProjectVolume(BaseModel):
    driver: str
    name: str
    """Human-readable volume name. Not the volume identifier."""


class DockerComposeProject(BaseModel):
    configs: dict[str, Any] = {}
    name: str
    networks: dict[str, dict[str, Any]]
    secrets: dict[str, Any] = {}
    services: dict[str, DockerComposeService] = {}
    volumes: dict[str, DockerComposeProjectVolume] = {}


def _generate_envfile_filename(ref_name: str, sensitive: bool) -> str:
    return ref_name + ("-secrets" if sensitive else "-configs") + ".env"


def envvarize(*values: str) -> str:
    return "_".join([v.upper().replace("-", "_") for v in values])


def generate_artifact_setting_envfile_filename(artifact_reference: ArtifactReference, sensitive: bool) -> str:
    return _generate_envfile_filename(
        f"{artifact_reference.project_name}-{artifact_reference.artifact_name}", sensitive
    )


def generate_resource_setting_envfile_filename(
    provided_resource_reference: ProvidedResourceReference, sensitive: bool
) -> str:
    return _generate_envfile_filename(
        f"{provided_resource_reference.project_name}-resources-{provided_resource_reference.resource_name}", sensitive
    )


@dataclass
class DockerComposeInfrastructureGenerator:
    """Generates docker compose projects."""

    def _add_envfile(self, service: DockerComposeService, filename: str, required: bool):
        """Add a list of BoundSettings to the Docker Compose Service being generated."""

        env = {"format": "raw", "path": filename, "required": required}

        if env not in service.env_file:
            service.env_file = service.env_file + [env]

    def add_artifact_setting(
        self, service: DockerComposeService, artifact_reference: ArtifactReference, setting: Setting
    ):
        self._add_envfile(
            service,
            generate_artifact_setting_envfile_filename(artifact_reference, setting.sensitive),
            setting.sensitive,
        )

    def add_bolt_to_compose_project(
        self,
        compose_project: DockerComposeProject,
        environment: Environment,
        bolt: Bolt,
        execution_parameters: ExecutionParameters,
        resource_providers: dict[ProvidedResourceReference, ResolvedProvidedResource],
        service_providers: dict[ProvidedServiceReference, ResolvedProvidedService],
    ):
        networks = compose_project.networks
        services = compose_project.services
        volumes = compose_project.volumes

        for artifact in bolt.artifacts:
            if not (artifact_execution := artifact.execution):
                continue

            artifact_ref_name = f"{bolt.project}-{artifact.name}"

            # We can generate this artifact!
            artifact_execution_parameters = execution_parameters.artifact_params(
                environment=environment, bolt=bolt, artifact=artifact
            )
            compose_service = self.generate_docker_compose_service_from_artifact(
                environment=environment,
                bolt=bolt,
                artifact=artifact,
                artifact_execution=artifact_execution,
                artifact_execution_parameters=artifact_execution_parameters,
                resource_providers=resource_providers,
                service_providers=service_providers,
            )

            # Create a "provider service" entry for every Resource Requirement
            for req in artifact_execution.requires.resources:
                _, resource_provider_artifact_reference = resource_providers[
                    ProvidedResourceReference(project_name=req.project_name, resource_name=req.resource_name)
                ]

                provider_service_name = f"ballista-resource-{req.project_name}-{req.resource_name}"
                compose_service.depends_on[provider_service_name] = {"condition": "service_healthy"}

                options = {
                    "artifact-project": bolt.project,
                    "artifact-name": artifact.name,
                    "artifact-version": bolt.version,
                    "resource-project": req.project_name,
                    "resource-name": req.resource_name,
                    "resource-instance-json": req.resource_instance.model_dump_json(exclude_unset=True),
                }

                services[provider_service_name] = DockerComposeService(
                    depends_on={
                        f"{resource_provider_artifact_reference.project_name}-{resource_provider_artifact_reference.artifact_name}": {
                            "condition": "service_healthy"
                        }
                    },
                    provider={"type": "ballista", "options": options},
                )

            for service in artifact_execution.provides.services:
                external_service_parameters = artifact_execution_parameters.external_services.get(service.name)
                if external_service_parameters and external_service_parameters.host is not None:
                    network_name = f"external-{external_service_parameters.host}"

                    if network_name not in networks:
                        networks[network_name] = {"name": network_name}

            services[artifact_ref_name] = compose_service

            volumes.update(
                {
                    f"{artifact_ref_name}-{volume.name}": DockerComposeProjectVolume(
                        driver="local",
                        name=volume.title.replace(" ", "-") if volume.title else volume.name.replace(" ", "-"),
                    )
                    for volume in artifact_execution.requires.volumes
                    if volume.persistent
                }
            )

        compose_project.networks = networks
        compose_project.services = services
        compose_project.volumes = volumes

    def generate_docker_compose_project_from_bolt(
        self,
        environment: Environment,
        bolt: Bolt,
        execution_parameters: ExecutionParameters,
        resource_providers: dict[ProvidedResourceReference, ResolvedProvidedResource],
        service_providers: dict[ProvidedServiceReference, ResolvedProvidedService],
    ) -> DockerComposeProject:
        """Generate a docker compose project."""

        compose_project = DockerComposeProject(
            name=bolt.project,
            networks={f"env-{environment.name}": {"internal": True, "name": f"env-{environment.name}"}},
            services={},
            volumes={},
        )

        self.add_bolt_to_compose_project(
            compose_project, environment, bolt, execution_parameters, resource_providers, service_providers
        )

        return compose_project

    def generate_docker_compose_service_from_artifact(
        self,
        environment: Environment,
        bolt: Bolt,
        artifact: Artifact,
        artifact_execution: ArtifactExecution,
        artifact_execution_parameters: ArtifactExecutionParameters,
        resource_providers: dict[ProvidedResourceReference, ResolvedProvidedResource],
        service_providers: dict[ProvidedServiceReference, ResolvedProvidedService],
    ) -> DockerComposeService:
        """Generate a docker compose Service definition for an ExecutableArtifact."""
        docker_image = artifact.type.docker_image
        if not docker_image:
            raise ValueError()

        env_network_name = f"env-{environment.name}"
        artifact_ref_name = _get_artifact_ref_name(bolt, artifact)
        artifact_reference = ArtifactReference(bolt.project, artifact.name, bolt.version)

        compose_service = DockerComposeService(container_name=artifact_ref_name, image=docker_image.image, networks={})

        # Building
        if build := docker_image.build:
            compose_service.build = {"target": build.target}
            if build.context:
                compose_service.build["context"] = build.context
            if build.dockerfile:
                compose_service.build["dockerfile"] = build.dockerfile

            # TODO: Implement better development specs
            compose_service.develop = {"watch": [{"action": "rebuild", "path": "."}]}

        # Virtual Provided Services
        extra_hosts = {vps.service.name: vps.ipv4_address for vps in bolt.provides.services}
        if extra_hosts:
            compose_service.extra_hosts = extra_hosts

        if compute_parameters := artifact_execution_parameters.compute:
            resource_max = {}
            resource_min = {}
            if max_cpu := compute_parameters.max_cpu:
                resource_max["cpus"] = str(max_cpu)
            if max_memory := compute_parameters.max_memory:
                resource_max["memory"] = f"{max_memory}g"
            if min_cpu := compute_parameters.min_cpu:
                resource_min["cpus"] = str(min_cpu)
            if min_memory := compute_parameters.min_memory:
                resource_min["memory"] = f"{min_memory}g"

            if resource_max or resource_min:
                compose_service.deploy = {"resources": {"limits": resource_max, "reservations": resource_min}}

        env = {}

        # TODO: Hoist these out so they can be provider services
        # Resource Requirements
        resource_settings: list[Setting] = []
        resource_service_requirements = []
        depends_keys = set()
        for resource_requirement in artifact_execution.requires.resources:
            provided_resource_reference = ProvidedResourceReference(
                project_name=resource_requirement.project_name, resource_name=resource_requirement.resource_name
            )
            provided_resource, provider_artifact_reference = resource_providers[provided_resource_reference]

            resource_settings.extend(provided_resource.configs)
            resource_settings.extend(provided_resource.secrets)

            prefix = (provided_resource_reference.project_name, provided_resource_reference.resource_name)
            resource_instance = resource_requirement.resource_instance
            aliases = resource_instance.alias

            # Re-alias the linked services according to the resource requirement's configuration.
            resource_service_requirements.extend(
                [
                    ServiceRequirement.model_validate(
                        {
                            service_requirement.project_name: {
                                service_requirement.artifact_name: {
                                    service_requirement.service_name: {
                                        "alias": {
                                            "host": aliases.get("host", envvarize(*prefix, "host")),
                                            "port": aliases.get("port", envvarize(*prefix, "port")),
                                            "secure": aliases.get("secure", envvarize(*prefix, "secure")),
                                        }
                                    }
                                }
                            }
                        }
                    )
                    for service_requirement in provided_resource.linked.services
                ]
            )

            if env_network_name not in compose_service.networks:
                compose_service.networks[env_network_name] = {}

            depends_keys.add(f"{provider_artifact_reference.project_name}-{provider_artifact_reference.artifact_name}")

        [
            self.add_artifact_setting(compose_service, artifact_reference, s)
            for s in artifact_execution.requires.configs + artifact_execution.requires.secrets + resource_settings
        ]

        # Required Services
        for service_requirement in artifact_execution.requires.services + resource_service_requirements:
            provided_service_reference = ProvidedServiceReference(
                service_requirement.project_name, service_requirement.artifact_name, service_requirement.service_name
            )
            provided_service, provider_artifact_reference, provided_service_host = service_providers[
                provided_service_reference
            ]
            port_service = provided_service.grpc or provided_service.http or provided_service.tcp
            if not port_service:
                # WTF is it?
                continue

            prefix = (
                provider_artifact_reference.project_name,
                provider_artifact_reference.artifact_name,
                provided_service.name,
            )
            service_instance = service_requirement.service_instance
            host_key = (service_instance.alias.host,) if service_instance.alias.host else prefix + ("host",)
            port_key = (service_instance.alias.port,) if service_instance.alias.port else prefix + ("port",)
            secure_key = (service_instance.alias.secure,) if service_instance.alias.secure else prefix + ("secure",)

            env.update(
                {
                    envvarize(*host_key): provided_service_host,
                    envvarize(*port_key): str(port_service),
                    envvarize(*secure_key): "true" if provided_service.secure else "false",
                }
            )

            if env_network_name not in compose_service.networks:
                compose_service.networks[env_network_name] = {}

            depends_keys.add(f"{provider_artifact_reference.project_name}-{provider_artifact_reference.artifact_name}")

        compose_service.depends_on = {key: {"condition": "service_healthy"} for key in depends_keys}

        # Provided Services
        services_provided = {}
        compose_service.ports = ports = []
        for service in artifact_execution.provides.services:
            port_service = service.grpc or service.http or service.tcp
            if port_service is None:
                # WTF is it, then? Needs a better abstraction.
                continue

            services_provided[service.name] = service
            if env_network_name not in compose_service.networks:
                compose_service.networks[env_network_name] = {}

            prefix = (service.name, "service")
            host = "localhost"
            path = "/"
            secure = service.secure
            env[envvarize(*prefix, "port")] = str(port_service)

            external_service_parameters = artifact_execution_parameters.external_services.get(service.name)
            if external_service_parameters and external_service_parameters.host is not None:
                host = external_service_parameters.host

                if external_service_parameters.path:
                    path = external_service_parameters.path
                if external_service_parameters.secure:
                    # Only set when true; no insecure downgrading.
                    secure = external_service_parameters.secure

                network_name = f"external-{host}"
                if network_name not in compose_service.networks:
                    compose_service.networks[network_name] = {"aliases": [host]}

                ports.append(
                    {
                        "name": service.name,
                        "published": str(external_service_parameters.port or port_service),
                        "target": str(port_service),
                    }
                )

            env[envvarize(*prefix, "host")] = host
            env[envvarize(*prefix, "secure")] = "true" if secure else "false"
            if service.http:
                env[envvarize(*prefix, "path")] = path

        # Healthchecks; processed after services as they can depend on them.
        if healthchecks := artifact_execution.provides.healthchecks:
            # Docker Compose only supports a single healthcheck
            if probe := (healthchecks.ready or healthchecks.alive or healthchecks.started):
                compose_service.healthcheck = _generate_healthcheck(probe, services_provided)

        # Volumes
        for volume in artifact_execution.requires.volumes:
            execution_volume_parameters = artifact_execution_parameters.volumes.get(volume.name)

            if volume.persistent:
                volume_options = None
                if execution_volume_parameters and execution_volume_parameters.path:
                    volume_options = {"subpath": execution_volume_parameters.path}

                compose_service.volumes.append(
                    DockerComposeServiceVolume(
                        source=f"{artifact_ref_name}-{volume.name}",
                        target=volume.path,
                        type="volume",
                        volume=volume_options,
                    )
                )
            else:
                tmpfs_options = {"size": f"{volume.capacity}G"}

                compose_service.volumes.append(
                    DockerComposeServiceVolume(target=volume.path, tmpfs=tmpfs_options, type="tmpfs")
                )

        if env:
            compose_service.environment = env

        return compose_service


def _get_artifact_ref_name(bolt: Bolt, artifact: Artifact) -> str:
    return f"{bolt.project}-{artifact.name}"


def _generate_healthcheck(probe: HealthcheckProbe, services: dict[str, ProvidedService]) -> dict:
    options = {
        "start_interval": "1s",
        "start_period": "60s",
    }

    if probe.exec:
        # Escape dollar signs so docker compose doesn't interpolate them.
        commands = [c.replace("$", "$$") for c in probe.exec.commands]
        return options | {"test": ["CMD-SHELL" if probe.exec.shell else "CMD", *commands]}

    port_probe = probe.grpc or probe.http or probe.tcp
    if port_probe is None:
        return {}

    port = port_probe.port
    service = None

    if port_probe.service:
        service = services.get(port_probe.service)
        if service is None:
            raise ValueError(f'Unknown referenced service "{port_probe.service}".')

    if probe.grpc:
        if service:
            if service.grpc is None:
                raise ValueError("Must reference a grpc service for a grpc probe.")
            port = service.grpc

        if not port:
            raise ValueError("GPRC probe bad.")

        # TODO: GRPC probe
        return options | {}

    if probe.http:
        path = probe.http.path or "/healthz"

        if service:
            if service.http is None:
                raise ValueError("Must reference an http service for an http probe.")

            port = service.http

        if not port:
            raise ValueError("HTTP probe bad.")

        return options | {"test": ["CMD-SHELL", f"curl -f http://localhost:{port}{path}"]}

    if probe.tcp:
        if service:
            if service.tcp is None:
                raise ValueError("Must reference a tcp service for a tcp probe.")

            port = service.tcp

        if not port:
            raise ValueError("TCP probe bad.")

        # TODO: TCP probe
        return options | {}

    return {}
