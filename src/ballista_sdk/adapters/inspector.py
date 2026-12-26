from collections.abc import AsyncGenerator, Collection, Iterable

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
    async def collect_required_projects(bolts: Iterable[Bolt]) -> AsyncGenerator[ProjectReference]:
        """Collect ProjectReferences of all required resources and services."""
        projects: set[ProjectReference] = set()
        for bolt in bolts:
            for artifact in bolt.artifacts:
                if not artifact.execution:
                    continue

                for rs in artifact.execution.requires.resources + artifact.execution.requires.services:
                    project_ref = ProjectReference(rs.project_name)

                    # TODO: This can be prettier once PEP 828 is implemented in 3.16.
                    if project_ref not in projects:
                        projects.add(project_ref)
                        yield project_ref

    @staticmethod
    async def list_artifacts(
        bolts: Iterable[Bolt],
        *,
        project_names: Collection[str] | None = None,
        artifact_names: Collection[str] | None = None,
        buildable: bool | None = None,
        executable: bool | None = None,
    ) -> AsyncGenerator[ArtifactReference]:
        """List Artifacts in the specified Bolts."""
        for ar in [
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
        ]:
            yield ar

    @staticmethod
    async def list_bolts(
        bolts: Iterable[Bolt], *, project_names: Collection[str] | None = None
    ) -> AsyncGenerator[BoltReference]:
        """List BoltReferences in the specified Bolts."""
        for b in [
            BoltReference(project_name=bolt.project, version=bolt.version)
            for bolt in bolts
            if not project_names or bolt.project in project_names
        ]:
            yield b

    @staticmethod
    async def list_projects(
        bolts: Iterable[Bolt], *, project_names: Collection[str] | None = None
    ) -> AsyncGenerator[ProjectReference]:
        for p in [
            ProjectReference(project_name=bolt.project)
            for bolt in bolts
            if not project_names or bolt.project in project_names
        ]:
            yield p

    @classmethod
    async def list_provided_resources(
        cls,
        bolts: Iterable[Bolt],
        *,
        project_names: Collection[str] | None = None,
        artifact_names: Collection[str] | None = None,
        resource_names: Collection[str] | None = None,
    ) -> AsyncGenerator[ResolvedProvidedResource]:
        """List ProvidedResources with the providing ArtifactReference in the specified Bolts."""
        async for vpr in BoltInspector.list_virtual_provided_resources(
            bolts, project_names=project_names, artifact_names=artifact_names, resource_names=resource_names
        ):
            yield vpr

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

                    yield ResolvedProvidedResource(
                        artifact_ref=ArtifactReference(
                            project_name=bolt.project,
                            artifact_name=artifact.name,
                            version=bolt.version,
                        ),
                        provided_resource=resource,
                    )

    @staticmethod
    async def list_provided_services(
        bolts: Iterable[Bolt],
        *,
        project_names: Collection[str] | None = None,
        artifact_names: Collection[str] | None = None,
        service_names: Collection[str] | None = None,
        service_types: Collection[ServiceType] | None = None,
        environment: Environment | None = None,
        execution_parameters: ExecutionParameters | None = None,
    ) -> AsyncGenerator[ResolvedProvidedService]:
        """List ProvidedServices with the providing ArtifactReference in the specified Bolts."""
        async for vps in BoltInspector.list_virtual_provided_services(
            bolts,
            project_names=project_names,
            artifact_names=artifact_names,
            service_names=service_names,
            service_types=service_types,
        ):
            yield vps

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

                    yield ResolvedProvidedService(
                        artifact_ref=ArtifactReference(
                            project_name=bolt.project,
                            artifact_name=artifact.name,
                            version=bolt.version,
                        ),
                        provided_service=service,
                        location=ServiceLocation(host, path, port, use_tls),
                    )

    @staticmethod
    async def list_resource_requirements(
        bolts: Iterable[Bolt],
        *,
        project_names: Collection[str] | None = None,
        artifact_names: Collection[str] | None = None,
        resource_project_names: Collection[str] | None = None,
        resource_names: Collection[str] | None = None,
    ) -> AsyncGenerator[tuple[ArtifactReference, ProvidedResourceReference]]:
        """List required Resources with the ArtifactReference requiring it and the ProvidedResourceReference."""
        for rr in [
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
        ]:
            yield rr

    @staticmethod
    async def list_service_requirements(
        bolts: Iterable[Bolt],
        *,
        project_names: Collection[str] | None = None,
        artifact_names: Collection[str] | None = None,
        service_project_names: Collection[str] | None = None,
        service_artifact_names: Collection[str] | None = None,
        service_names: Collection[str] | None = None,
        service_types: Collection[ServiceType] | None = None,
    ) -> AsyncGenerator[tuple[ArtifactReference, ProvidedServiceReference]]:
        """List required Services with the ArtifactReference requiring it and the ProvidedServiceReference."""
        for sr in [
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
        ]:
            yield sr

    @staticmethod
    async def list_virtual_provided_resources(
        bolts: Iterable[Bolt],
        *,
        project_names: Collection[str] | None = None,
        artifact_names: Collection[str] | None = None,
        resource_names: Collection[str] | None = None,
    ) -> AsyncGenerator[ResolvedProvidedResource]:
        for bolt in bolts:
            if project_names and bolt.project not in project_names:
                continue

            for vpr in bolt.provides.resources:
                if artifact_names and vpr.artifact not in artifact_names:
                    continue
                elif resource_names and vpr.resource.name not in resource_names:
                    continue

                yield ResolvedProvidedResource(
                    artifact_ref=ArtifactReference(
                        project_name=bolt.project,
                        artifact_name=vpr.artifact,
                        version=bolt.version,
                    ),
                    provided_resource=vpr.resource,
                )

    @staticmethod
    async def list_virtual_provided_services(
        bolts: Iterable[Bolt],
        *,
        project_names: Collection[str] | None = None,
        artifact_names: Collection[str] | None = None,
        service_names: Collection[str] | None = None,
        service_types: Collection[ServiceType] | None = None,
    ) -> AsyncGenerator[ResolvedProvidedService]:
        for bolt in bolts:
            if project_names and bolt.project not in project_names:
                continue

            for vps in bolt.provides.services:
                if artifact_names and vps.artifact not in artifact_names:
                    continue
                elif service_names and vps.service.name not in service_names:
                    continue

                yield ResolvedProvidedService(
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

    @classmethod
    def resolve_artifact_reference(cls, bolts: Iterable[Bolt], artifact_ref: ArtifactReference) -> Artifact:
        """Resolves an `ArtifactReference` in the specified Bolts, returning the complete `Artifact` if found.

        Raises:
            ArtifactNotFound: Artifact could not be found.
        """
        for bolt in bolts:
            if bolt.project != artifact_ref.project_name or bolt.version != artifact_ref.version:
                continue

            for artifact in bolt.artifacts:
                if artifact.name == artifact_ref.artifact_name:
                    return artifact

        raise ArtifactNotFound(artifact_ref)

    @classmethod
    def resolve_bolt_reference(cls, bolts: Iterable[Bolt], bolt_reference: BoltReference) -> Bolt:
        """Resolves a `BoltReference` in the specified Bolts, returning the complete `Bolt` if found.

        Raises:
            BoltNotFound: Bolt could not be found.
        """
        for bolt in bolts:
            if bolt.project == bolt_reference.project_name and bolt.version == bolt_reference.version:
                return bolt

        raise BoltNotFound(bolt_reference)

    @classmethod
    async def resolve_resource_requirement(
        cls, bolts: Iterable[Bolt], resource_requirement: ResourceRequirement
    ) -> ResolvedProvidedResource:
        """Resolves a `ResourceRequirement` in the specified Bolts, returning a Resource with the providing ArtifactReference.

        Raises:
            ProvidedResourceNotFound: Resource could not be found.
        """
        async for match in cls.list_provided_resources(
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
    async def resolve_service_requirement(
        cls,
        bolts: Iterable[Bolt],
        service_requirement: ServiceRequirement,
        *,
        environment: Environment | None = None,
        execution_parameters: ExecutionParameters | None = None,
    ) -> ResolvedProvidedService:
        """Resolves a `ServiceRequirement` in the specified `Environment`, returning a Service with the providing ArtifactReference.

        Raises:
            ProvidedServiceNotFound: Service could not be found.
        """
        async for match in cls.list_provided_services(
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
