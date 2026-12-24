from collections.abc import Collection, Iterable

from ballista_sdk.api.v1 import (
    Artifact,
    Bolt,
    Environment,
    ExecutionParameters,
    ResourceRequirement,
    ServiceRequirement,
    ServiceType,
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
    ServiceLocation,
)


class BoltInspector:
    """Lists and resolves against Bolts."""

    @staticmethod
    def collect_required_projects(bolts: Iterable[Bolt]) -> set[ProjectReference]:
        """Collect ProjectReferences of all required resources and services."""
        projects: set[ProjectReference] = set()
        for bolt in bolts:
            for artifact in bolt.artifacts:
                if not artifact.execution:
                    continue

                for resource in artifact.execution.requires.resources:
                    projects.add(ProjectReference(resource.project_name))

                for service in artifact.execution.requires.services:
                    projects.add(ProjectReference(service.project_name))

        return projects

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
        bolt_provided_virtual_resources = BoltInspector.list_virtual_provided_resources(
            bolts, project_names=project_names, artifact_names=artifact_names, resource_names=resource_names
        )

        artifact_provided_resources = []
        for bolt in bolts:
            if project_names and bolt.project not in project_names:
                continue

            for artifact in bolt.artifacts:
                if artifact_names and artifact.name not in artifact_names:
                    continue

                if not artifact.execution or not artifact.execution.provides:
                    continue

                for resource in artifact.execution.provides.resources:
                    if resource_names and resource.name not in resource_names:
                        continue

                    artifact_provided_resources.append(
                        ResolvedProvidedResource(
                            artifact_ref=ArtifactReference(
                                project_name=bolt.project,
                                artifact_name=artifact.name,
                                version=bolt.version,
                            ),
                            provided_resource=resource,
                        )
                    )

        return bolt_provided_virtual_resources + artifact_provided_resources

    @staticmethod
    def list_provided_services(
        bolts: Iterable[Bolt],
        *,
        project_names: Collection[str] | None = None,
        artifact_names: Collection[str] | None = None,
        service_names: Collection[str] | None = None,
        service_types: Collection[ServiceType] | None = None,
        environment: Environment | None = None,
        execution_parameters: ExecutionParameters | None = None,
    ) -> list[ResolvedProvidedService]:
        """List ProvidedServices with the providing ArtifactReference in the specified Bolts."""
        bolt_provided_virtual_services = BoltInspector.list_virtual_provided_services(
            bolts,
            project_names=project_names,
            artifact_names=artifact_names,
            service_names=service_names,
            service_types=service_types,
        )

        artifact_provided_services = []
        for bolt in bolts:
            if project_names and bolt.project not in project_names:
                continue

            for artifact in bolt.artifacts:
                if artifact_names and artifact.name not in artifact_names:
                    continue

                if not artifact.execution or not artifact.execution.provides:
                    continue

                for service in artifact.execution.provides.services:
                    if service_names and service.name not in service_names:
                        continue

                    host = service.name
                    path = service.service_path
                    port = service.service_port
                    use_tls = service.use_tls
                    if environment and execution_parameters:
                        service_execution_parameters = execution_parameters.external_service_params_by_name(
                            environment.name, bolt.project, artifact.name, service.name
                        )
                        if not service_execution_parameters.host:
                            # If service has no host defined here, it isn't locatable, so its skipped.
                            continue

                        host = service_execution_parameters.host
                        path = service_execution_parameters.path or path
                        port = service_execution_parameters.port or port
                        use_tls = service_execution_parameters.use_tls or use_tls

                    artifact_provided_services.append(
                        ResolvedProvidedService(
                            artifact_ref=ArtifactReference(
                                project_name=bolt.project,
                                artifact_name=artifact.name,
                                version=bolt.version,
                            ),
                            provided_service=service,
                            location=ServiceLocation(host, path, port, use_tls),
                        )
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
    ) -> list[tuple[ArtifactReference, ProvidedResourceReference]]:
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

    @staticmethod
    def list_virtual_provided_resources(
        bolts: Iterable[Bolt],
        *,
        project_names: Collection[str] | None = None,
        artifact_names: Collection[str] | None = None,
        resource_names: Collection[str] | None = None,
    ) -> list[ResolvedProvidedResource]:
        provided_services = []

        for bolt in bolts:
            if project_names and bolt.project not in project_names:
                continue

            provided_services.extend(
                [
                    ResolvedProvidedResource(
                        artifact_ref=ArtifactReference(
                            project_name=bolt.project,
                            artifact_name=vpr.artifact,
                            version=bolt.version,
                        ),
                        provided_resource=vpr.resource,
                    )
                    for vpr in bolt.provides.resources
                    if (not artifact_names or vpr.artifact in artifact_names)
                    and (not resource_names or vpr.resource.name in resource_names)
                ]
            )

        return provided_services

    @staticmethod
    def list_virtual_provided_services(
        bolts: Iterable[Bolt],
        *,
        project_names: Collection[str] | None = None,
        artifact_names: Collection[str] | None = None,
        service_names: Collection[str] | None = None,
        service_types: Collection[ServiceType] | None = None,
    ) -> list[ResolvedProvidedService]:
        provided_services = []

        for bolt in bolts:
            if project_names and bolt.project not in project_names:
                continue

            provided_services.extend(
                [
                    ResolvedProvidedService(
                        artifact_ref=ArtifactReference(
                            project_name=bolt.project,
                            artifact_name=vps.artifact,
                            version=bolt.version,
                        ),
                        provided_service=vps.service,
                        location=ServiceLocation(
                            vps.ipv4_address, vps.service.service_path, vps.service.service_port, vps.service.use_tls
                        ),
                    )
                    for vps in bolt.provides.services
                    if (not artifact_names or vps.artifact in artifact_names)
                    and (not service_names or vps.service.name in service_names)
                ]
            )

        return provided_services

    @classmethod
    def resolve_artifact_reference(cls, bolts: Iterable[Bolt], artifact_ref: ArtifactReference) -> Artifact:
        """Resolves a reference to an Artifact in the specified Environment, returning the Artifact it was from. Raises UnknownArtifact if it cannot be found."""
        for bolt in bolts:
            if bolt.project != artifact_ref.project_name or bolt.version != artifact_ref.version:
                continue

            for artifact in bolt.artifacts:
                if artifact.name == artifact_ref.artifact_name:
                    return artifact

        raise ArtifactNotFound(artifact_ref)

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
        environment: Environment | None = None,
        execution_parameters: ExecutionParameters | None = None,
    ) -> ResolvedProvidedService:
        """Resolves a `ServiceRequirement` in the specified `Environment`, returning a Service with the providing ArtifactReference. Raises UnknownService if dependency cannot be met."""
        for match in cls.list_provided_services(
            bolts,
            project_names=[service_requirement.project_name],
            artifact_names=[service_requirement.artifact_name],
            service_names=[service_requirement.service_name],
            environment=environment,
            execution_parameters=execution_parameters,
        ):
            return match

        raise ProvidedServiceNotFound(
            ProvidedServiceReference(
                project_name=service_requirement.project_name,
                artifact_name=service_requirement.artifact_name,
                service_name=service_requirement.service_name,
            )
        )
