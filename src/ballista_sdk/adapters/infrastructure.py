from __future__ import annotations

from collections.abc import Collection, Iterable
from typing import Protocol

from ballista_sdk.api.v1 import (
    Artifact,
    Bolt,
    Environment,
    ExecutionParameters,
    ExternalizedServiceParameters,
    ProvidedResource,
    ProvidedService,
    ResourceRequirement,
    ResourceStatus,
    ServiceRequirement,
    ServiceType,
    SettingValue,
)

from .exceptions import ProvidedResourceNotFound, ProvidedServiceNotFound, ResourceNotFound
from .inspector import BoltInspector
from .primitives import (
    ArtifactReference,
    BoundArtifactSetting,
    BoundResourceSetting,
    ProvidedResourceReference,
    ProvidedServiceReference,
    ResolvedProvidedResource,
    ResolvedProvidedService,
    ServiceLocation,
)
from .repository import BoltRepository
from .resources.provider import ResourceProvider
from .resources.rest import RESTResourceProviderTransport
from .settings import SETTING_DEFAULT_VALUES, SettingsAdapter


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
        """List resolved `ProvidedResource`s in the specified `Environment`."""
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
        """List resolved `ProvidedService`s in the specified `Environment`."""
        ...

    async def list_resource_requirements(
        self,
        environment: E,
        *,
        project_names: Collection[str] | None = None,
        artifact_names: Collection[str] | None = None,
        resource_project_names: Collection[str] | None = None,
        resource_names: Collection[str] | None = None,
    ) -> Iterable[tuple[ArtifactReference, ProvidedResourceReference]]:
        """List Resources required by other Artifacts in the specified `Environment`."""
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
        """List Services required by other Artifacts in the specified `Environment`."""
        ...

    async def resolve_provided_resource_reference(
        self, environment: E, provided_resource_ref: ProvidedResourceReference
    ) -> ResolvedProvidedResource:
        """Resolves a `ProvidedResourceReference` fulfilled in the specified `Environment`."""
        pass

    async def resolve_provided_service_reference(
        self,
        environment: E,
        provided_service_ref: ProvidedServiceReference,
        *,
        externalized: bool = False,
    ) -> ResolvedProvidedService:
        """Resolves a `ProvidedServiceReference` fulfilled in the specified `Environment`."""
        pass

    async def resolve_resource_requirement(
        self, environment: E, resource_requirement: ResourceRequirement
    ) -> ResolvedProvidedResource:
        """Resolves a `ResourceRequirement` fulfilled in the specified `Environment`, returning a `ProvidedResource` with an ArtifactReference. Raises UnknownResource if dependency cannot be met."""
        ...

    async def resolve_service_requirement(
        self,
        environment: E,
        service_requirement: ServiceRequirement,
        *,
        externalized: bool = False,
    ) -> ResolvedProvidedService:
        """Resolves a `ServiceRequirement` fulfilled in the specified `Environment`, returning a `ProvidedService` with an `ArtifactReference` and address to reach it. Raises UnknownService if dependency cannot be met."""
        ...


def _destroy_resources(artifact: ArtifactReference, environment: Environment):
    pass


def envvarize(*values: str) -> str:
    return "_".join([v.upper().replace("-", "_") for v in values])


def service_requirements_from_provided_resource(
    provided_resource: ProvidedResource,
    resource_requirement: ResourceRequirement | None = None,
) -> Iterable[ServiceRequirement]:
    """Extract `ServiceRequirement`s from a `ProvidedResource`, optionally including a `ResourceRequirement` for aliases."""
    prefix = provided_resource.prefix
    aliases = resource_requirement.resource_instance.alias if resource_requirement else {}
    for service_requirement in provided_resource.linked.services:
        yield ServiceRequirement.model_validate(
            {
                service_requirement.project_name: {
                    service_requirement.artifact_name: {
                        service_requirement.service_name: {
                            "alias": {
                                "host": aliases.get("host", f"{prefix}_HOST"),
                                "path": aliases.get("path", f"{prefix}_PATH"),
                                "port": aliases.get("port", f"{prefix}_PORT"),
                                "use_tls": aliases.get("use_tls", f"{prefix}_USE_TLS"),
                            }
                        }
                    }
                }
            }
        )


def _service_location_context(
    location: ServiceLocation,
    host_key: tuple[str, ...],
    path_key: tuple[str, ...],
    port_key: tuple[str, ...],
    use_tls_key: tuple[str, ...],
) -> dict[str, str]:
    return (
        {envvarize(*host_key): location.host}
        | ({envvarize(*path_key): location.path} if location.path is not None else {})
        | {
            envvarize(*port_key): str(location.port),
            envvarize(*use_tls_key): "true" if location.use_tls else "false",
        }
    )


def create_context_from_service_requirements(
    service_requirements: Iterable[ServiceRequirement],
    service_providers: dict[ProvidedServiceReference, ResolvedProvidedService],
) -> dict[str, str]:
    context: dict[str, str] = {}
    for service_requirement in service_requirements:
        provided_service_reference = ProvidedServiceReference(
            service_requirement.project_name,
            service_requirement.artifact_name,
            service_requirement.service_name,
        )
        _, _, location = service_providers[provided_service_reference]

        prefix = provided_service_reference
        service_instance = service_requirement.service_instance
        host_key = (service_instance.alias.host,) if service_instance.alias.host else prefix + ("HOST",)
        path_key = (service_instance.alias.path,) if service_instance.alias.path else prefix + ("PATH",)
        port_key = (service_instance.alias.port,) if service_instance.alias.port else prefix + ("PORT",)
        use_tls_key = (service_instance.alias.use_tls,) if service_instance.alias.use_tls else prefix + ("USE_TLS",)

        context.update(_service_location_context(location, host_key, path_key, port_key, use_tls_key))

    return context


def create_context_from_provided_services(
    provided_services: Iterable[ProvidedService],
    externalized_service_parameters: dict[str, ExternalizedServiceParameters],
) -> dict[str, str]:
    """Create context with details on how a `ProvidedService` is being executed."""
    context: dict[str, str] = {}
    for service in provided_services:
        host = "localhost"
        path = service.service_path
        params = externalized_service_parameters.get(service.name)
        if params:
            if params.host:
                host = params.host
            if params.path:
                path = params.path

        # Host and Path are not defined by the ProvidedService, so they can be determined by execution parameters.
        location = ServiceLocation(host, path, service.service_port, service.use_tls)

        prefix = (service.name, "service")
        context.update(
            _service_location_context(
                location,
                prefix + ("HOST",),
                prefix + ("PATH",),
                prefix + ("PORT",),
                prefix + ("USE_TLS",),
            )
        )

    return context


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
    resource_provider: ResourceProvider,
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

    try:
        # Get the status first to force an update if needed.
        _, resource_status, _ = await resource_provider.get_resource_status(environment, artifact_ref, resource)

        if resource_status != ResourceStatus.DESTROYING and force_update:
            # Resource exists; force an update.
            _, config_values, secret_values = await resource_provider.update_resource(
                environment, artifact_ref, resource
            )

        else:
            return []

    except ResourceNotFound:
        # Resource not found, so provision it.
        _, config_values, secret_values = await resource_provider.provision_resource(
            environment, artifact_ref, resource
        )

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

    aliases = resource.alias
    provided_resource_ref = resolved_provided_resource.provided_resource_ref
    return [
        (
            BoundResourceSetting(
                artifact_ref,
                provided_resource_ref,
                setting,
                resource,
                aliases.get(setting.name),
            ),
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
) -> ResourceProvider:
    """Transport a `ResolvedProvidedResource` with its defined transport method into a `ResourceProvider` that can be used for lifecycle management.

    Args:
        adapter: An `InfrastructureAdapter` that will use the transported `ResourceProvider`.
        environment: An execution `Environment`.
        resolved_provided_resource: The `ResolvedProvidedResource` the `ResourceProvider` manages.
        externalized: Indicates if communication is internal or external to the environment.

    Raises:
        NotImplementedError: Attempting to transport unsupported methods.
        ValueError: Attempting to transport a Resource that doesn't have a defined transport method.

    Returns:
        `ResourceProvider` capable of remote communication.
    """
    provided_resource = resolved_provided_resource.provided_resource

    if not provided_resource.transport:
        raise ValueError("Not transportable.")

    artifact_ref = resolved_provided_resource.artifact_ref
    if rest_transport := provided_resource.transport.rest:
        service_reference = ProvidedServiceReference(
            artifact_ref.project_name,
            artifact_ref.artifact_name,
            rest_transport.service,
        )
        _, _, location = await adapter.resolve_provided_service_reference(
            environment, service_reference, externalized=externalized
        )
        protocol = "https" if location.use_tls else "http"

        # TODO: Will need a better URL fragment combiner
        return RESTResourceProviderTransport(
            ProvidedResourceReference(
                project_name=artifact_ref.project_name,
                resource_name=provided_resource.name,
            ),
            f"{protocol}://{location.host}:{location.port}{location.path}{rest_transport.path}",
        )

    else:
        raise NotImplementedError("Not yet implemented.")


async def resolve_artifact_resource_requirements(adapter: InfrastructureAdapter, environment: Environment, bolt: Bolt):
    resource_providers: dict[ProvidedResourceReference, ResolvedProvidedResource] = {}

    for artifact in bolt.artifacts:
        if not artifact.execution:
            continue

        for resource_requirement in artifact.execution.requires.resources:
            provided_resource_ref = ProvidedResourceReference(
                project_name=resource_requirement.project_name,
                resource_name=resource_requirement.resource_name,
            )

            if provided_resource_ref not in resource_providers:
                # Attempt to resolve from the Bolt first.
                try:
                    resolution = BoltInspector.resolve_resource_requirement([bolt], resource_requirement)

                except ProvidedResourceNotFound:
                    resolution = await adapter.resolve_resource_requirement(environment, resource_requirement)

                resource_providers[provided_resource_ref] = resolution

    return resource_providers


async def resolve_artifact_requirements(
    adapter: InfrastructureAdapter,
    environment: Environment,
    bolt: Bolt,
    *,
    externalized: bool = False,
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
            provided_resource_ref = ProvidedResourceReference(
                project_name=resource_requirement.project_name,
                resource_name=resource_requirement.resource_name,
            )

            if provided_resource_ref not in resource_providers:
                # Attempt to resolve from the Bolt first.
                try:
                    resolution = BoltInspector.resolve_resource_requirement([bolt], resource_requirement)

                except ProvidedResourceNotFound:
                    resolution = await adapter.resolve_resource_requirement(environment, resource_requirement)

                resource_providers[provided_resource_ref] = resolution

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
                        [bolt],
                        service_requirement,
                        environment=environment,
                        execution_parameters=execution_parameters,
                    )

                except ProvidedServiceNotFound:
                    resolution = await adapter.resolve_service_requirement(
                        environment, service_requirement, externalized=externalized
                    )

                service_providers[provided_service_reference] = resolution

    return resource_providers, service_providers


type EnvironmentWithAdapter = tuple[Environment, InfrastructureAdapter]
