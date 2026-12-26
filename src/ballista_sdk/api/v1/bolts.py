from typing import Annotated, Literal

from pydantic import BaseModel, Field

from .artifacts import Artifact
from .common import BaseNamedModel
from .resources import VirtualProvidedResource
from .services import VirtualProvidedService


class BoltProvides(BaseModel, frozen=True):
    resources: Annotated[list[VirtualProvidedResource], Field(description="Virtual resources.")] = []
    services: Annotated[list[VirtualProvidedService], Field(description="Virtual services")] = []


class Bolt(BaseModel, frozen=True):
    """A deployable bundle of artifact definitions."""

    # TODO: Fix the versioning thing
    api_version: Annotated[
        Literal["v1"], Field(description="API version the Bolt is adhering to.", title="API Version")
    ] = "v1"
    artifacts: Annotated[list[Artifact], Field(description="List of artifacts.")] = []
    project: Annotated[str, Field(description="Project name.")]
    """Unique name of project."""
    provides: Annotated[BoltProvides, Field(default_factory=BoltProvides)]
    version: Annotated[
        str,
        Field(
            description="Version of Bolt. When not provided, required to be given before artifacts can be built or executed."
        ),
    ]


class Project(BaseNamedModel, frozen=True):
    pass
