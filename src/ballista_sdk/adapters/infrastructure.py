from __future__ import annotations

from collections.abc import Collection, Iterable
from typing import Protocol

from ballista_sdk.api.v1 import (
    Artifact,
    Bolt,
    Environment,
    ExecutionParameters,
    ResourceRequirement,
    ResourceStatus,
    ServiceRequirement,
    ServiceType,
    SettingValue,
)

from .exceptions import (
    ProvidedResourceNotFound,
    ProvidedServiceNotFound,
)
from .inspector import BoltInspector
from .primitives import (
    ArtifactReference,
    ProvidedResourceReference,
    ProvidedServiceReference,
    ResolvedProvidedResource,
    ResolvedProvidedService,
)
from .repository import BoltRepository
from .resources.transports import ResourceProviderTransport, RESTResourceProviderTransport
from .settings import SETTING_DEFAULT_VALUES, BoundArtifactSetting, BoundResourceSetting, BoundSetting, SettingsAdapter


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

    async def get_execution_parameters(self, environment: E, bolt: Bolt) -> ExecutionParameters:
        """Returns the ExecutionParameters used when deploying a specified Bolt and Environment."""
        ...

    def get_development_environment(self, name: str, title: str) -> E:
        """Get an Environment instance suited for development."""
        ...

    async def interact(self, environment: E, bolt: Bolt):
        """Start an interactive development session that automatically builds, deploys, and tears down the Bolt."""
        ...

    async def list_provided_resources(
        self,
        environment: E,
        *,
        project_names: Collection[str] | None = None,
        artifact_names: Collection[str] | None = None,
        resource_names: Collection[str] | None = None,
    ) -> Iterable[ResolvedProvidedResource]:
        """List available Resources with the providing ArtifactReference in the specified Environments."""
        ...

    async def list_provided_services(
        self,
        environment: E,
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
        environment: E,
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
        environment: E,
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


def _destroy_resources(artifact: ArtifactReference, environment: Environment):
    pass


async def pair_artifact_settings_with_values(
    bolt: Bolt, artifact: Artifact
) -> list[tuple[BoundArtifactSetting, SettingValue]]:
    """Pair all Artifact settings with default values according to their types."""
    if not artifact.execution:
        return []

    return [
        (
            BoundArtifactSetting(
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


# TODO: Put this somewhere else?
async def pair_resource_settings_with_values(
    transport: ResourceProviderTransport,
    environment: Environment,
    artifact_ref: ArtifactReference,
    resolved_provided_resource: ResolvedProvidedResource,
    resource_requirement: ResourceRequirement,
    *,
    force_update: bool = False,
) -> list[tuple[BoundResourceSetting, SettingValue]]:
    """Pair BoundResourceSettings and values based on the status of the Resource."""
    provided_resource = resolved_provided_resource.provided_resource

    resource = resource_requirement.resource_instance

    resource_status, _, _ = await transport.get_resource_status(environment, artifact_ref, resource)

    if resource_status == ResourceStatus.NOT_FOUND:
        # Resource not found, so provision it.
        _, config_values, secret_values = await transport.provision_resource(environment, artifact_ref, resource)

        required_settings_missing = [
            s
            for settings, values in [
                (provided_resource.configs, config_values),
                (provided_resource.secrets, secret_values),
            ]
            for s in settings
            if s.required and values.get(s.name) is None
        ]
        if required_settings_missing:
            raise Exception(f"NEEDED: f{required_settings_missing}")

    elif force_update:
        # Resource exists; force an update.
        _, config_values, secret_values = await transport.update_resource(environment, artifact_ref, resource)

    else:
        return []

    aliases = resource.alias
    provided_resource_ref = resolved_provided_resource.provided_resource_reference
    return [
        (
            BoundResourceSetting(artifact_ref, provided_resource_ref, setting, resource, aliases.get(setting.name)),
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
    *,
    externalized: bool = False,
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
        resolved_provided_service = await adapter.resolve_provided_service_reference(
            environment, service_reference, externalized=externalized
        )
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

    # Use the same ExecutionParameters the adapter does.
    execution_parameters = None
    if externalized:
        execution_parameters = await adapter.get_execution_parameters(environment, bolt)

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
                        [bolt], service_requirement, environment=environment, execution_parameters=execution_parameters
                    )

                except ProvidedServiceNotFound:
                    resolution = await adapter.resolve_service_requirement(
                        environment, service_requirement, externalized=externalized
                    )

                service_providers[provided_service_reference] = resolution

    return resource_providers, service_providers


type EnvironmentWithAdapter = tuple[Environment, InfrastructureAdapter]
