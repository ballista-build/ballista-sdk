from __future__ import annotations

import os
import subprocess
import tempfile
from collections.abc import Collection
from dataclasses import dataclass, field
from typing import Literal

import yaml

from ballista_sdk.adapters.exceptions import (
    ProvidedResourceNotFound,
    ProvidedResourceReference,
    ProvidedServiceNotFound,
    ProvidedServiceReference,
)
from ballista_sdk.adapters.infrastructure import (
    InfrastructureAdapter,
    resolve_artifact_requirements,
)
from ballista_sdk.adapters.inspector import BoltInspector
from ballista_sdk.adapters.primitives import (
    ArtifactReference,
    BoltReference,
    ProjectReference,
    ResolvedProvidedResource,
    ResolvedProvidedService,
)
from ballista_sdk.api.v1 import (
    Artifact,
    ArtifactType,
    Bolt,
    Environment,
    EnvironmentTier,
    ExecutionParameters,
    ResourceRequirement,
    ResourceStatus,
    ServiceRequirement,
    ServiceType,
)

from .generation import DockerComposeInfrastructureGenerator, DockerComposeProject
from .settings import DockerComposeSettingsAdapter


@dataclass
class DockerComposeInfrastructureAdapter(InfrastructureAdapter, DockerComposeInfrastructureGenerator):
    execution_parameters: ExecutionParameters = field(default_factory=ExecutionParameters)
    _bolts: list[Bolt] = field(default_factory=list)
    _settings_adapter: DockerComposeSettingsAdapter = field(default_factory=DockerComposeSettingsAdapter, init=False)

    @property
    def name(self) -> Literal["docker-compose"]:
        return "docker-compose"

    @property
    def configs_adapter(self) -> DockerComposeSettingsAdapter:
        return self._settings_adapter

    @property
    def secrets_adapter(self) -> DockerComposeSettingsAdapter:
        return self._settings_adapter

    async def _generate_and_call_compose(self, environment: Environment, bolt: Bolt, commands: list[str]):
        """Generate a docker compose file and call a command against it."""
        resource_providers, service_providers = await resolve_artifact_requirements(self, environment, bolt)

        execution_parameters = await self.get_execution_parameters(environment, bolt)

        projects_added = set()
        # Add the primary Bolt to execute.
        compose_project = self.generate_docker_compose_project_from_bolt(
            environment=environment,
            bolt=bolt,
            execution_parameters=execution_parameters,
            resource_providers=resource_providers,
            service_providers=service_providers,
        )
        projects_added.add(bolt.project)

        # Sift through the internal bolts and add projects needed to fulfill requirements.
        platform_bolts = self._bolts
        needed_projects = BoltInspector.collect_required_projects([bolt] + platform_bolts)
        for platform_bolt in platform_bolts:
            if (
                ProjectReference(platform_bolt.project) in needed_projects
                and platform_bolt.project not in projects_added
            ):
                self.add_bolt_to_compose_project(
                    compose_project,
                    environment,
                    platform_bolt,
                    execution_parameters,
                    resource_providers,
                    service_providers,
                )
                projects_added.add(platform_bolt.project)

        # Create a temporary file filled with docker compose YAML and use that to call docker compose commands
        with tempfile.NamedTemporaryFile() as f:
            docker_compose_dict = compose_project.model_dump(exclude_none=True, exclude_unset=True)
            # print(yaml.dump(docker_compose_dict, indent=2))
            yaml.dump(docker_compose_dict, stream=f, encoding="utf-8", indent=2)

            args = ["docker", "compose", "--project-directory", os.getcwd(), "--file", f.name, *commands]

            subprocess.run(args)

    async def deploy(self, environment: Environment, bolt: Bolt, *, wait: bool = False):
        commands = ["up", "--detach", "--remove-orphans"]
        if wait:
            commands.append("--wait")

        await self._generate_and_call_compose(environment, bolt, commands)

    async def get_execution_parameters(self, environment: Environment, bolt: Bolt) -> ExecutionParameters:
        return self.execution_parameters

    def get_development_environment(self, name: str, title: str) -> Environment:
        return Environment(name=name, tier=EnvironmentTier.DEVELOPMENT, title=title)

    async def interact(self, environment: Environment, bolt: Bolt):
        commands = ["up", "--build", "--remove-orphans"]
        # commands = ["events"]

        await self._generate_and_call_compose(environment, bolt, commands)

    def _destroy_resources(self, artifact: ArtifactReference, environment: Environment):
        pass

    async def list_artifacts(
        self,
        environment: Environment,
        *,
        project_names: Collection[str] | None = None,
        artifact_names: Collection[str] | None = None,
        buildable: bool | None = None,
        executable: bool | None = None,
    ) -> list[ArtifactReference]:
        return BoltInspector.list_artifacts(
            self._bolts,
            project_names=project_names,
            artifact_names=artifact_names,
            buildable=buildable,
            executable=executable,
        )

    async def list_artifact_types(self, environment: Environment) -> list[ArtifactType]:
        return [ArtifactType(name="docker_image", title="Docker Image")]

    async def list_bolts(
        self, environment: Environment, *, project_names: Collection[str] | None = None
    ) -> list[BoltReference]:
        return BoltInspector.list_bolts(self._bolts, project_names=project_names)

    async def list_projects(
        self, environment: Environment, *, project_names: Collection[str] | None = None
    ) -> list[ProjectReference]:
        return BoltInspector.list_projects(self._bolts, project_names=project_names)

    async def list_provided_resources(
        self,
        environment: Environment,
        *,
        project_names: Collection[str] | None = None,
        artifact_names: Collection[str] | None = None,
        resource_names: Collection[str] | None = None,
    ) -> list[ResolvedProvidedResource]:
        """List Provided Resources with a providing ArtifactReference in the specified Environment."""

        return BoltInspector.list_provided_resources(
            self._bolts, project_names=project_names, artifact_names=artifact_names, resource_names=resource_names
        )

    async def list_provided_services(
        self,
        environment: Environment,
        *,
        project_names: Collection[str] | None = None,
        artifact_names: Collection[str] | None = None,
        service_names: Collection[str] | None = None,
        service_types: Collection[ServiceType] | None = None,
        externalized: bool = False,
    ) -> list[ResolvedProvidedService]:
        """List Provided Services with a providing ArtifactReference in the specified Environment."""

        return BoltInspector.list_provided_services(
            self._bolts,
            project_names=project_names,
            artifact_names=artifact_names,
            service_names=service_names,
            service_types=service_types,
            environment=environment if externalized else None,
            execution_parameters=self.execution_parameters if externalized else None,
        )

    async def list_resource_requirements(
        self,
        environment: Environment,
        *,
        project_names: Collection[str] | None = None,
        artifact_names: Collection[str] | None = None,
        resource_project_names: Collection[str] | None = None,
        resource_names: Collection[str] | None = None,
        resource_statuses: Collection[ResourceStatus] | None = None,
    ) -> list[tuple[ArtifactReference, ProvidedResourceReference, ResourceStatus]]:
        """List Resources in specified Environment."""
        return BoltInspector.list_resource_requirements(
            self._bolts,
            project_names=project_names,
            artifact_names=artifact_names,
            resource_project_names=resource_project_names,
            resource_names=resource_names,
            resource_statuses=resource_statuses,
        )

    async def list_service_requirements(
        self,
        environment: Environment,
        *,
        project_names: Collection[str] | None = None,
        artifact_names: Collection[str] | None = None,
        service_project_names: Collection[str] | None = None,
        service_artifact_names: Collection[str] | None = None,
        service_names: Collection[str] | None = None,
        service_types: Collection[ServiceType] | None = None,
    ) -> list[tuple[ArtifactReference, ProvidedServiceReference]]:
        return BoltInspector.list_service_requirements(
            self._bolts,
            project_names=project_names,
            artifact_names=artifact_names,
            service_project_names=service_project_names,
            service_artifact_names=service_artifact_names,
            service_names=service_names,
            service_types=service_types,
        )

    async def get_bolts_for_resources(self, environment: Environment, bolt):
        bolts = []

        deque = []
        for a in bolt.artifacts:
            pass

        return bolts

    async def provision_resources(self, environment: Environment, artifact, resource_requirement) -> list:
        # Turn on loaded bolts that are needed for resource providers
        # Call
        return []

    async def resolve_artifact_reference(
        self, environment: Environment, artifact_reference: ArtifactReference
    ) -> Artifact:
        return BoltInspector.resolve_artifact_reference(self._bolts, artifact_reference)

    async def resolve_bolt_reference(self, environment: Environment, bolt_reference: BoltReference) -> Bolt:
        return BoltInspector.resolve_bolt_reference(self._bolts, bolt_reference)

    async def resolve_provided_resource_reference(
        self, environment: Environment, provided_resource_reference: ProvidedResourceReference
    ) -> ResolvedProvidedResource:
        for resolved_provided_resource in await self.list_provided_resources(
            environment,
            project_names=[provided_resource_reference.project_name],
            resource_names=[provided_resource_reference.resource_name],
        ):
            return resolved_provided_resource

        raise ProvidedResourceNotFound(provided_resource_reference)

    async def resolve_provided_service_reference(
        self,
        environment: Environment,
        provided_service_reference: ProvidedServiceReference,
        *,
        externalized: bool = False,
    ) -> ResolvedProvidedService:
        for resolved_provided_service in await self.list_provided_services(
            environment,
            project_names=[provided_service_reference.project_name],
            artifact_names=[provided_service_reference.artifact_name],
            service_names=[provided_service_reference.service_name],
            externalized=externalized,
        ):
            return resolved_provided_service

        raise ProvidedServiceNotFound(provided_service_reference)

    async def resolve_resource_requirement(
        self, environment: Environment, resource_requirement: ResourceRequirement
    ) -> ResolvedProvidedResource:
        return await self.resolve_provided_resource_reference(
            environment,
            ProvidedResourceReference(
                project_name=resource_requirement.project_name, resource_name=resource_requirement.resource_name
            ),
        )

    async def resolve_service_requirement(
        self, environment: Environment, service_requirement: ServiceRequirement, *, externalized: bool = False
    ) -> ResolvedProvidedService:
        return await self.resolve_provided_service_reference(
            environment,
            ProvidedServiceReference(
                project_name=service_requirement.project_name,
                artifact_name=service_requirement.artifact_name,
                service_name=service_requirement.service_name,
            ),
            externalized=externalized,
        )

    async def remove(self, environment: Environment, bolt: Bolt, *, wait: bool = False):
        await self._generate_and_call_compose(environment, bolt, ["down"])
