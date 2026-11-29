from typing import Annotated

from pydantic import BaseModel, Field

from .common import BaseNamedModel, BaseOneOfModel
from .healthchecks import ProvidedHealthchecks
from .resources import ProvidedResource, ResourceRequirement
from .services import ProvidedService, ServiceRequirement
from .settings import Config, Secret

#
# Execution
#


##
## Configs
##
class ConfigRequirement(Config):
    pass


##
## Secrets
##
class SecretRequirement(Secret):
    pass


##
## Volumes
##
class VolumeRequirement(BaseNamedModel):
    capacity: Annotated[float, Field(description="Minimum storage capacity required, measured in Gibibytes.")] = 0.01
    path: Annotated[str, Field(description="Path inside service to access volume.")]
    persistent: Annotated[
        bool, Field(description="Indicates if volume data should persist outside execution lifecycle.")
    ] = True


class ArtifactExecutionProvides(BaseModel):
    """Provides from Artifact execution."""

    # TODO: Make ArtifactType another thing that is provided
    # artifact_types: Annotated[ProvidedArtifactType | None, Field()] = None
    healthchecks: Annotated[
        ProvidedHealthchecks | None,
        Field(description="Healthchecks to monitor execution lifecycle."),
    ] = None
    resources: Annotated[
        list[ProvidedResource], Field(description="List of Resources provided when executing the artifact.")
    ] = []
    services: Annotated[
        list[ProvidedService],
        Field(description="List of Services provided when executing the Artifact."),
    ] = []


class ArtifactExecutionRequires(BaseModel):
    """Requirements for Artifact execution."""

    configs: Annotated[
        list[ConfigRequirement], Field(description="List of non-sensitive settings optional for execution.")
    ] = []
    resources: Annotated[list[ResourceRequirement], Field(description="List of Resources required for execution.")] = []
    secrets: Annotated[
        list[SecretRequirement], Field(description="List of sensitive settings required for execution.")
    ] = []
    services: Annotated[list[ServiceRequirement], Field(description="List of Services required for execution.")] = []
    volumes: Annotated[list[VolumeRequirement], Field(description="List of Volumes required for execution.")] = []


class ArtifactExecution(BaseModel):
    provides: Annotated[ArtifactExecutionProvides, Field(default_factory=ArtifactExecutionProvides)]
    requires: Annotated[ArtifactExecutionRequires, Field(default_factory=ArtifactExecutionRequires)]


#
# Artifact Types
#
class DockerImageBuildRequirements(BaseModel):
    """Requirements for building a Docker Image Artifact."""

    context: Annotated[str | None, Field()] = None
    dockerfile: Annotated[
        str | None,
        Field(
            description="Name of Dockerfile, relative to project root, to find the indicated `dockerfile_target`.",
        ),
    ] = None
    target: Annotated[
        str,
        Field(
            description="Name of target inside Dockerfile that will contain the artifact.",
            title="Target",
        ),
    ]


class ArtifactType(BaseNamedModel):
    pass


class DockerImageArtifactTypeRequirement(BaseModel):
    build: Annotated[DockerImageBuildRequirements | None, Field(description="")] = None
    image: Annotated[str | None, Field(description="Existing Docker image name and tag.")] = None


class ArtifactTypeRequirement(BaseOneOfModel):
    docker_image: Annotated[DockerImageArtifactTypeRequirement, Field(description="Artifact is a Docker image.")]


class Artifact(BaseNamedModel):
    annotations: Annotated[dict[str, str], Field(description="Annotations describing artifact.")] = {}
    execution: Annotated[ArtifactExecution | None, Field()] = None
    type: Annotated[ArtifactTypeRequirement, Field(description="Type of artifact.")]
