"""Internal primitives."""

from typing import NamedTuple, Protocol

from ballista_sdk.api.v1 import ProvidedResource, ProvidedService, ResourceInstance, Setting


class ProjectReference(NamedTuple):
    """Reference to a Project by its unique name."""

    project_name: str


class BoltReference(NamedTuple):
    """Reference to a Bolt by its unique Project name and version."""

    project_name: str
    version: str


class ArtifactReference(NamedTuple):
    """Reference to an Artifact by its name, a version, and the Project's name its in."""

    project_name: str
    artifact_name: str
    version: str


class ProvidedResourceReference(NamedTuple):
    """Reference to a Provided Resource by its name and the Project's name its in."""

    project_name: str
    resource_name: str


class ProvidedServiceReference(NamedTuple):
    """Reference to a Provided Service by its name, the Artifact's name, and the Project's name its in."""

    project_name: str
    artifact_name: str
    service_name: str


class ResolvedProvidedResource(NamedTuple):
    """`ProvidedResource` with an `ArtifactReference` to the providing `Artifact`."""

    artifact_ref: ArtifactReference
    provided_resource: ProvidedResource

    @property
    def provided_resource_ref(self) -> ProvidedResourceReference:
        """Get a `ProvidedResourceReference` to the `ProvidedResource`."""
        return ProvidedResourceReference(
            project_name=self.artifact_ref.project_name, resource_name=self.provided_resource.name
        )


class ServiceLocation(NamedTuple):
    """Location of a `ProvidedService`."""

    host: str
    path: str | None
    port: int
    use_tls: bool


class ResolvedProvidedService(NamedTuple):
    """`ProvidedService` with an `ArtifactReference` to the providing `Artifact` and its resolved `ServiceLocation`."""

    artifact_ref: ArtifactReference
    provided_service: ProvidedService
    location: ServiceLocation

    @property
    def provided_service_ref(self) -> ProvidedServiceReference:
        """Gets a `ProvidedServiceReference` to the `ProvidedService`."""
        return ProvidedServiceReference(
            project_name=self.artifact_ref.project_name,
            artifact_name=self.artifact_ref.artifact_name,
            service_name=self.provided_service.name,
        )


class BoundSetting(Protocol):
    """A Setting bound to an Artifact."""

    @property
    def artifact_ref(self) -> ArtifactReference:
        """ArtifactReference bound to a Setting."""
        ...

    @property
    def setting(self) -> Setting:
        """Setting bound to an Artifact."""
        ...

    @property
    def names(self) -> tuple[str, ...]:
        """Name of Artifact + Setting."""
        ...


class BoundArtifactSetting(NamedTuple):
    """A Setting from a specific Artifact bound for its own use."""

    artifact_ref: ArtifactReference
    """ArtifactReference setting is bound to."""
    setting: Setting
    """Setting to bind to an Artifact."""
    alias: str | None = None

    @property
    def names(self) -> tuple[str, ...]:
        if self.alias:
            return (self.alias,)

        return (self.setting.name,)


class BoundResourceSetting(NamedTuple):
    """A Setting from a ProvidedResource bound for use by a specific Artifact."""

    artifact_ref: ArtifactReference
    provided_resource_ref: ProvidedResourceReference
    setting: Setting
    resource: ResourceInstance
    alias: str | None = None

    @property
    def names(self) -> tuple[str, ...]:
        if self.alias:
            return (self.alias,)

        resource_fields = dict(self.resource)
        resource_fields.pop("alias", None)

        return (
            self.provided_resource_ref
            + tuple("null" if v is None else str(v) for v in resource_fields.values())
            + (self.setting.name,)
        )
