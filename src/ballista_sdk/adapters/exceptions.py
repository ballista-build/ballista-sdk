from dataclasses import dataclass

from ballista_sdk.api.v1 import ResourceInstance

from .primitives import ArtifactReference, BoltReference, ProvidedResourceReference, ProvidedServiceReference


@dataclass
class BoltException(Exception):
    """Base for Bolt exceptions."""

    bolt_ref: BoltReference


class BoltNotFound(BoltException):
    """Bolt referenced was not found."""


class BoltArtifactTypesUnavailable(BoltException):
    """Bolt could not be deployed because none of its Artifacts had fulfilled ArtifactTypes."""


@dataclass
class ArtifactException(Exception):
    """Base for Artifact exceptions."""

    artifact_ref: ArtifactReference


class ArtifactNotFound(ArtifactException):
    """Artifact referenced was not found."""


@dataclass
class ProvidedResourceException(Exception):
    provided_resource_ref: ProvidedResourceReference


class ProvidedResourceNotFound(ProvidedResourceException):
    """Provided Resource referenced is unknown."""


@dataclass
class ProvidedServiceException(Exception):
    provided_service_ref: ProvidedServiceReference


class ProvidedServiceNotFound(ProvidedServiceException):
    """Provided Service referenced is not found."""


@dataclass
class ResourceException[R: ResourceInstance = ResourceInstance](ProvidedResourceException, ArtifactException):
    """Exceptions for Resources."""

    resource: R


class ResourceAlreadyExists[R: ResourceInstance = ResourceInstance](ResourceException[R]):
    """Resource already exists."""


class ResourceNotFound[R: ResourceInstance = ResourceInstance](ResourceException[R]):
    """Resource not found."""


class ResourceHasDependents[R: ResourceInstance = ResourceInstance](ResourceException[R]):
    """Resource has dependents."""


class SettingMissing(ValueError):
    pass
