from __future__ import annotations

from collections.abc import Collection, Iterable
from typing import Protocol

from ballista_sdk.api.v1 import (
    Artifact,
    Bolt,
    Environment,
    ExecutionParameters,
    ResourceInstance,
    ResourceRequirement,
    ResourceStatus,
    ServiceRequirement,
    ServiceType,
    SettingValue,
)

from .exceptions import (
    ArtifactNotFound,
    BoltNotFound,
    ProvidedResourceNotFound,
    ProvidedServiceNotFound,
)
from .primitives import (
    ArtifactReference,
    BoltReference,
    ProjectReference,
    ProvidedResourceReference,
    ProvidedServiceReference,
    ResolvedProvidedResource,
    ResolvedProvidedService,
)
from .repository import BoltRepository
from .resources.transports import ResourceProviderTransport, RESTResourceProviderTransport
from .settings import SETTING_DEFAULT_VALUES, BoundSetting, SettingsAdapter


class InfrastructureAdapter[E: Environment = Environment](BoltRepository[E], Protocol):
    """Infastructure adapter for executing Artifacts in Environments.

    InfrastructureAdapters encapsulate the following capabilities:
    - Bolt repository.
    - Executing supported types of Artifacts.
    """

    @property
    def configs_adapter(self) -> SettingsAdapter:
        """Settings adapter specifically to manage Configs."""
        ...

    @property
    def secrets_adapter(self) -> SettingsAdapter:
        """Settings adapter specifically to manage Secrets."""
        ...

    async def get_execution_parameters(self, bolt: Bolt, environment: E) -> ExecutionParameters:
        """Returns the ExecutionParameters used when deploying a specified Bolt and Environment."""
        ...

    def get_development_environment(self, name: str, title: str) -> E:
        """Get an Environment instance suited for development."""
        ...

    async def interact(self, bolt: Bolt, environment: E):
        """Start an interactive development session that automatically builds, deploys, and tears down the Bolt."""
        ...

    async def list_provided_resources(
        self,
        environments: Collection[E],
        *,
        project_names: Collection[str] | None = None,
        artifact_names: Collection[str] | None = None,
        resource_names: Collection[str] | None = None,
    ) -> Iterable[ResolvedProvidedResource]:
        """List available Resources with the providing ArtifactReference in the specified Environments."""
        ...

    async def list_provided_services(
        self,
        environments: Collection[E],
        *,
        project_names: Collection[str] | None = None,
        artifact_names: Collection[str] | None = None,
        service_names: Collection[str] | None = None,
        service_types: Collection[ServiceType] | None = None,
        externalized: bool = False,
    ) -> Iterable[ResolvedProvidedService]:
        """List Services in the specified Environments."""
        ...

    async def list_resource_requirements(
        self,
        environments: Collection[E],
        *,
        project_names: Collection[str] | None = None,
        artifact_names: Collection[str] | None = None,
        resource_project_names: Collection[str] | None = None,
        resource_names: Collection[str] | None = None,
        resource_statuses: Collection[ResourceStatus] | None = None,
    ) -> Iterable[tuple[ArtifactReference, ProvidedResourceReference, ResourceStatus]]:
        """List Resources required by other Artifacts in the specified Environments."""
        ...

    async def list_service_requirements(
        self,
        environments: Collection[E],
        *,
        project_names: Collection[str] | None = None,
        artifact_names: Collection[str] | None = None,
        service_project_names: Collection[str] | None = None,
        service_artifact_names: Collection[str] | None = None,
        service_names: Collection[str] | None = None,
        service_types: Collection[ServiceType] | None = None,
    ) -> Iterable[tuple[ArtifactReference, ProvidedServiceReference]]:
        """List Services required by other Artifacts in the specified Environments."""
        ...

    async def resolve_provided_resource_reference(
        self, environment: E, provided_resource_reference: ProvidedResourceReference
    ) -> ResolvedProvidedResource:
        """Resolves a `ProvidedResourceReference` fulfilled in the specified `Environment`."""
        pass

    async def resolve_provided_service_reference(
        self, environment: E, provided_service_reference: ProvidedServiceReference, *, externalized: bool = False
    ) -> ResolvedProvidedService:
        """Resolves a `ProvidedServiceReference` fulfilled in the specified `Environment`."""
        pass

    async def resolve_resource_requirement(
        self, environment: E, resource_requirement: ResourceRequirement
    ) -> ResolvedProvidedResource:
        """Resolves a `ResourceRequirement` fulfilled in the specified `Environment`, returning a `ProvidedResource` with an ArtifactReference. Raises UnknownResource if dependency cannot be met."""
        ...

    async def resolve_service_requirement(
        self, environment: E, service_requirement: ServiceRequirement, *, externalized: bool = False
    ) -> ResolvedProvidedService:
        """Resolves a `ServiceRequirement` fulfilled in the specified `Environment`, returning a `ProvidedService` with an `ArtifactReference` and address to reach it. Raises UnknownService if dependency cannot be met."""
        ...


class BoltInspector:
    """Lists and resolves against Bolts."""

    @staticmethod
    def list_artifacts(
        bolts: Iterable[Bolt],
        *,
        project_names: Collection[str] | None = None,
        artifact_names: Collection[str] | None = None,
        buildable: bool | None = None,
        executable: bool | None = None,
    ) -> list[ArtifactReference]:
        """List Artifacts in the specified Bolts."""
        return [
            ArtifactReference(
                project_name=bolt.project,
                artifact_name=artifact.name,
                version=bolt.version,
            )
            for bolt in bolts
            if not project_names or bolt.project in project_names
            for artifact in bolt.artifacts
            if (not artifact_names or artifact.name in artifact_names)
            and (buildable is None or bool(artifact.build) == buildable)
            and (executable is None or bool(artifact.execution) == executable)
        ]

    @staticmethod
    def list_bolts(bolts: Iterable[Bolt], *, project_names: Collection[str] | None = None) -> list[BoltReference]:
        """List BoltReferences in the specified Bolts."""
        return [
            BoltReference(project_name=bolt.project, version=bolt.version)
            for bolt in bolts
            if not project_names or bolt.project in project_names
        ]

    @staticmethod
    def list_projects(bolts: Iterable[Bolt], *, project_names: Collection[str] | None = None) -> list[ProjectReference]:
        return [
            ProjectReference(project_name=bolt.project)
            for bolt in bolts
            if not project_names or bolt.project in project_names
        ]

    @classmethod
    def list_provided_resources(
        cls,
        bolts: Iterable[Bolt],
        *,
        project_names: Collection[str] | None = None,
        artifact_names: Collection[str] | None = None,
        resource_names: Collection[str] | None = None,
    ) -> list[ResolvedProvidedResource]:
        """List ProvidedResources with the providing ArtifactReference in the specified Bolts."""
        return [
            ResolvedProvidedResource(
                provided_resource=resource,
                artifact_reference=ArtifactReference(
                    project_name=bolt.project,
                    artifact_name=artifact.name,
                    version=bolt.version,
                ),
            )
            for bolt in bolts
            if not project_names or bolt.project in project_names
            for artifact in bolt.artifacts
            if artifact.execution
            and artifact.execution.provides
            and (not artifact_names or artifact.name in artifact_names)
            for resource in artifact.execution.provides.resources
            if not resource_names or resource.name in resource_names
        ]

    @staticmethod
    def list_provided_services(
        bolts: Iterable[Bolt],
        *,
        project_names: Collection[str] | None = None,
        artifact_names: Collection[str] | None = None,
        service_names: Collection[str] | None = None,
        service_types: Collection[ServiceType] | None = None,
        externalized: bool = False,
    ) -> list[ResolvedProvidedService]:
        """List ProvidedServices with the providing ArtifactReference in the specified Bolts."""
        bolt_provided_virtual_services = []
        artifact_provided_services = []

        for bolt in bolts:
            if project_names and bolt.project not in project_names:
                continue

            bolt_provided_virtual_services.extend(
                [
                    ResolvedProvidedService(
                        provided_service=vps.service,
                        artifact_reference=ArtifactReference(
                            project_name=bolt.project,
                            artifact_name=vps.artifact,
                            version=bolt.version,
                        ),
                        host=vps.ipv4_address,
                    )
                    for vps in bolt.provides.services
                    if (not artifact_names or vps.artifact in artifact_names)
                    and (not service_names or vps.service.name in service_names)
                ]
            )

            if externalized:
                # Skip artifact services, as we don't know how they are externalized
                continue

            for artifact in bolt.artifacts:
                if artifact_names and artifact.name not in artifact_names:
                    continue

                if not artifact.execution or not artifact.execution.provides:
                    continue

                artifact_provided_services.extend(
                    [
                        ResolvedProvidedService(
                            provided_service=service,
                            artifact_reference=ArtifactReference(
                                project_name=bolt.project,
                                artifact_name=artifact.name,
                                version=bolt.version,
                            ),
                            host=service.name,
                        )
                        for service in artifact.execution.provides.services
                        if not service_names or service.name in service_names
                    ]
                )

        return bolt_provided_virtual_services + artifact_provided_services

    @staticmethod
    def list_resource_requirements(
        bolts: Iterable[Bolt],
        *,
        project_names: Collection[str] | None = None,
        artifact_names: Collection[str] | None = None,
        resource_project_names: Collection[str] | None = None,
        resource_names: Collection[str] | None = None,
        resource_statuses: Collection[ResourceStatus] | None = None,
    ) -> list[tuple[ArtifactReference, ProvidedResourceReference, ResourceStatus]]:
        """List required Resources with the ArtifactReference requiring it and the ProvidedResourceReference."""
        return [
            (
                ArtifactReference(
                    project_name=bolt.project,
                    artifact_name=artifact.name,
                    version=bolt.version,
                ),
                ProvidedResourceReference(
                    project_name=resource_requirement.project_name,
                    resource_name=resource_requirement.resource_name,
                ),
                ResourceStatus.UNKNOWN,
            )
            for bolt in bolts
            if not project_names or bolt.project in project_names
            for artifact in bolt.artifacts
            if artifact.execution
            and artifact.execution.requires
            and (not artifact_names or artifact.name in artifact_names)
            for resource_requirement in artifact.execution.requires.resources
            if (not resource_project_names or resource_requirement.project_name in resource_project_names)
            and (not resource_names or resource_requirement.resource_name in resource_names)
        ]

    @staticmethod
    def list_service_requirements(
        bolts: Iterable[Bolt],
        *,
        project_names: Collection[str] | None = None,
        artifact_names: Collection[str] | None = None,
        service_project_names: Collection[str] | None = None,
        service_artifact_names: Collection[str] | None = None,
        service_names: Collection[str] | None = None,
        service_types: Collection[ServiceType] | None = None,
    ) -> list[tuple[ArtifactReference, ProvidedServiceReference]]:
        """List required Services with the ArtifactReference requiring it and the ProvidedServiceReference."""
        return [
            (
                ArtifactReference(
                    project_name=bolt.project,
                    artifact_name=artifact.name,
                    version=bolt.version,
                ),
                ProvidedServiceReference(
                    project_name=service_requirement.project_name,
                    artifact_name=service_requirement.artifact_name,
                    service_name=service_requirement.service_name,
                ),
            )
            for bolt in bolts
            if not project_names or bolt.project in project_names
            for artifact in bolt.artifacts
            if artifact.execution
            and artifact.execution.requires
            and (not artifact_names or artifact.name in artifact_names)
            for service_requirement in artifact.execution.requires.services
            if (not service_project_names or service_requirement.project_name in service_project_names)
            and (not service_artifact_names or service_requirement.artifact_name in service_artifact_names)
            and (not service_names or service_requirement.service_name in service_names)
        ]

    @classmethod
    def resolve_artifact_reference(cls, bolts: Iterable[Bolt], artifact_reference: ArtifactReference) -> Artifact:
        """Resolves a reference to an Artifact in the specified Environment, returning the Artifact it was from. Raises UnknownArtifact if it cannot be found."""
        for bolt in bolts:
            if bolt.project != artifact_reference.project_name or bolt.version != artifact_reference.version:
                continue

            for artifact in bolt.artifacts:
                if artifact.name == artifact_reference.artifact_name:
                    return artifact

        raise ArtifactNotFound(artifact_reference)

    @classmethod
    def resolve_bolt_reference(cls, bolts: Iterable[Bolt], bolt_reference: BoltReference) -> Bolt:
        for bolt in bolts:
            if bolt.project == bolt_reference.project_name and bolt.version == bolt_reference.version:
                return bolt

        raise BoltNotFound(bolt_reference)

    @classmethod
    def resolve_resource_requirement(
        cls, bolts: Iterable[Bolt], resource_requirement: ResourceRequirement
    ) -> ResolvedProvidedResource:
        """Resolves a `ResourceRequirement` in the specified Environment, returning a Resource with the providing ArtifactReference. Raises UnknownResource if dependency cannot be met."""
        for match in cls.list_provided_resources(
            bolts,
            project_names=[resource_requirement.project_name],
            resource_names=[resource_requirement.resource_name],
        ):
            return match

        raise ProvidedResourceNotFound(
            ProvidedResourceReference(
                project_name=resource_requirement.project_name,
                resource_name=resource_requirement.resource_name,
            )
        )

    @classmethod
    def resolve_service_requirement(
        cls,
        bolts: Iterable[Bolt],
        service_requirement: ServiceRequirement,
        *,
        externalized: bool = False,
    ) -> ResolvedProvidedService:
        """Resolves a `ServiceRequirement` in the specified `Environment`, returning a Service with the providing ArtifactReference. Raises UnknownService if dependency cannot be met."""
        for match in cls.list_provided_services(
            bolts,
            project_names=[service_requirement.project_name],
            artifact_names=[service_requirement.artifact_name],
            service_names=[service_requirement.service_name],
            externalized=externalized,
        ):
            return match

        raise ProvidedServiceNotFound(
            ProvidedServiceReference(
                project_name=service_requirement.project_name,
                artifact_name=service_requirement.artifact_name,
                service_name=service_requirement.service_name,
            )
        )


def _destroy_resources(artifact: ArtifactReference, environment: Environment):
    pass


async def init_artifact_settings_to_write(
    environment: Environment, bolt: Bolt, artifact: Artifact
) -> list[tuple[BoundSetting, SettingValue]]:
    if not artifact.execution:
        return []

    return [
        (
            BoundSetting(
                ArtifactReference(
                    project_name=bolt.project,
                    artifact_name=artifact.name,
                    version=bolt.version,
                ),
                setting,
            ),
            SETTING_DEFAULT_VALUES[setting.type],
        )
        for setting in artifact.execution.requires.secrets
    ]


# TODO: Put this somewhere else
async def get_resource_settings_to_write(
    transport: ResourceProviderTransport,
    environment: Environment,
    artifact: ArtifactReference,
    resolved_provided_resource: ResolvedProvidedResource,
    resource_requirement: ResourceRequirement,
    *,
    force_update: bool = False,
) -> list[tuple[BoundSetting, SettingValue]]:
    """Get BoundSettings and values to write."""
    provided_resource = resolved_provided_resource.provided_resource
    provided_resource_reference = resolved_provided_resource.provided_resource_reference
    resource = resource_requirement.resource_instance

    resource_status, _, _ = await transport.get_resource_status(environment, artifact, resource)

    if resource_status == ResourceStatus.NOT_FOUND:
        # Resource not found, so provision it.
        _, config_values, secret_values = await transport.provision_resource(environment, artifact, resource)

        # Verify all secrets are accounted for, as they ARE required.
        missing_secrets = [s.name for s in provided_resource.secrets if secret_values.get(s.name) is None]
        if missing_secrets:
            raise Exception(f"NEEDED: f{missing_secrets}")

    elif force_update:
        # Resource exists; force an update.
        _, config_values, secret_values = await transport.update_resource(environment, artifact, resource)

    else:
        return []

    return [
        (
            BoundSetting(artifact, setting, provided_resource_reference, resource),
            values[setting.name],
        )
        for settings, values in [
            (provided_resource.configs, config_values),
            (provided_resource.secrets, secret_values),
        ]
        for setting in settings
    ]


async def transport_resource_provider(
    adapter: InfrastructureAdapter,
    environment: Environment,
    resolved_provided_resource: ResolvedProvidedResource,
) -> ResourceProviderTransport:
    """Create a Transport to communicate with a Resource Provider."""
    provided_resource = resolved_provided_resource.provided_resource

    if not provided_resource.transport:
        raise ValueError()

    artifact_reference = resolved_provided_resource.artifact_reference
    if rest_transport := provided_resource.transport.rest:
        service_reference = ProvidedServiceReference(
            artifact_reference.project_name, artifact_reference.artifact_name, rest_transport.service
        )
        resolved_provided_service = await adapter.resolve_provided_service_reference(environment, service_reference)
        provided_service = resolved_provided_service.provided_service
        protocol = "https" if provided_service.secure else "http"

        return RESTResourceProviderTransport(
            ProvidedResourceReference(
                project_name=artifact_reference.project_name,
                resource_name=provided_resource.name,
            ),
            f"{protocol}://{resolved_provided_service.host}:{provided_service.service_port}{rest_transport.path}",
        )

    raise ValueError()


async def resolve_artifact_resource_requirements(adapter: InfrastructureAdapter, environment: Environment, bolt: Bolt):
    resource_providers: dict[ProvidedResourceReference, ResolvedProvidedResource] = {}

    for artifact in bolt.artifacts:
        if not artifact.execution:
            continue

        for resource_requirement in artifact.execution.requires.resources:
            provided_resource_reference = ProvidedResourceReference(
                project_name=resource_requirement.project_name,
                resource_name=resource_requirement.resource_name,
            )

            if provided_resource_reference not in resource_providers:
                # Attempt to resolve from the Bolt first.
                try:
                    resolution = BoltInspector.resolve_resource_requirement([bolt], resource_requirement)

                except ProvidedResourceNotFound:
                    resolution = await adapter.resolve_resource_requirement(environment, resource_requirement)

                resource_providers[provided_resource_reference] = resolution

    return resource_providers


async def resolve_artifact_requirements(
    adapter: InfrastructureAdapter, environment: Environment, bolt: Bolt, *, externalized: bool = False
) -> tuple[
    dict[ProvidedResourceReference, ResolvedProvidedResource],
    dict[ProvidedServiceReference, ResolvedProvidedService],
]:
    resource_providers: dict[ProvidedResourceReference, ResolvedProvidedResource] = {}
    service_providers: dict[ProvidedServiceReference, ResolvedProvidedService] = {}

    for artifact in bolt.artifacts:
        if not artifact.execution:
            continue

        resource_service_requirements = []
        for resource_requirement in artifact.execution.requires.resources:
            provided_resource_reference = ProvidedResourceReference(
                project_name=resource_requirement.project_name,
                resource_name=resource_requirement.resource_name,
            )

            if provided_resource_reference not in resource_providers:
                # Attempt to resolve from the Bolt first.
                try:
                    resolution = BoltInspector.resolve_resource_requirement([bolt], resource_requirement)

                except ProvidedResourceNotFound:
                    resolution = await adapter.resolve_resource_requirement(environment, resource_requirement)

                resource_providers[provided_resource_reference] = resolution

                # Add any linked services to our requirements
                resource_service_requirements.extend(resolution.provided_resource.linked.services)

        for service_requirement in resource_service_requirements + artifact.execution.requires.services:
            provided_service_reference = ProvidedServiceReference(
                project_name=service_requirement.project_name,
                artifact_name=service_requirement.artifact_name,
                service_name=service_requirement.service_name,
            )

            if provided_service_reference not in service_providers:
                # Attempt to resolve from the Bolt first.
                try:
                    resolution = BoltInspector.resolve_service_requirement(
                        [bolt], service_requirement, externalized=externalized
                    )

                except ProvidedServiceNotFound:
                    resolution = await adapter.resolve_service_requirement(
                        environment, service_requirement, externalized=externalized
                    )

                service_providers[provided_service_reference] = resolution

    return resource_providers, service_providers


type EnvironmentWithAdapter = tuple[Environment, InfrastructureAdapter]
