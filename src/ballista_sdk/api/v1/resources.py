from enum import StrEnum, auto
from typing import Annotated

from openapi_pydantic import DataType, Schema
from pydantic import BaseModel, Field, create_model

from .common import ENVVAR_PATTERN, AliasField, BaseNamedModel, BaseOneOfModel
from .services import ServiceRequirement
from .settings import Config, Secret


class ProvidedResourceConfig(Config):
    pass


class ProvidedResourceSecret(Secret):
    pass


ProvidedResourceSetting = ProvidedResourceConfig | ProvidedResourceSecret


class ProvidedResourceRequirementSchema(Schema, frozen=True):
    """Schema defining a ResourceRequirement."""

    pass


class ResourceInstance(BaseModel):
    """Instance of data for a ResourceRequirement."""


class _BaseServiceResourceTransport(BaseModel):
    service: Annotated[
        str,
        Field(
            description="Unique identifier of service where a Resource Management API is available.",
            title="Service Name",
        ),
    ]
    """Unique identifier of service where a Resource management API is available."""


class RESTProvidedResourceTransport(_BaseServiceResourceTransport):
    """Resource Provider communication via REST."""

    path: Annotated[str, Field(description="HTTP path where the Resource Management REST API is available.")]


class ProvidedResourceTransportMethod(BaseOneOfModel):
    # exec: Annotated[actions.ExecAction | None, Field()] = None
    # grpc: Annotated[GRPCHealthCheckAction | None, Field()] = None
    rest: Annotated[RESTProvidedResourceTransport | None, Field()] = None
    # tcp: Annotated[actions.TCPAction | None, Field()] = None


class ProvidedResourceLinkedItems(BaseModel):
    configs: Annotated[
        list[str], Field(description="Configs that are linked from the Resource Provider to the Artifact.")
    ] = []
    secrets: Annotated[
        list[str], Field(description="Secrets that are linked from the Resource Provider to the Artifact.")
    ] = []
    services: Annotated[
        list[ServiceRequirement],
        Field(
            description="Services that are given along with the Resource. Treated like ServiceRequirements for the artifact."
        ),
    ] = []


class ProvidedResource(BaseNamedModel):
    """Resource available to use as an Artifact requirement."""

    configs: Annotated[
        list[ProvidedResourceConfig],
        Field(description="Configs that are provisioned and provided to the Artifact."),
    ] = []
    linked: Annotated[ProvidedResourceLinkedItems, Field(default_factory=ProvidedResourceLinkedItems)]
    prefix: Annotated[
        str,
        Field(
            description="Default prefix of environment variables received by Artifact.",
            pattern=ENVVAR_PATTERN,
            min_length=1,
        ),
    ]
    requirements: Annotated[
        ProvidedResourceRequirementSchema,
        Field(
            alias="requirements",
            default_factory=ProvidedResourceRequirementSchema,
            description="OpenAPI Schema representing requirements for a resource.",
        ),
    ]
    secrets: Annotated[
        list[ProvidedResourceSecret],
        Field(description="Secrets that are provisioned and provided to the Artifact"),
    ] = []
    transport: Annotated[
        ProvidedResourceTransportMethod | None,
        Field(
            description="Transport method for communication with Resource Provider. If not specified, resource lifecycle is managed externally."
        ),
    ] = None

    def get_instance_model(self, project_title: str) -> type[ResourceInstance]:
        return _schema_to_model(
            self.prefix,
            self.requirements,
            self.configs + self.secrets,
            f"{project_title}{self.name}ResourceInstance",
        )


class VirtualProvidedResource(BaseModel):
    """A static IPv4 address for a ProvidedResource, pretending to be executed in an Artifact. The address is expected to be external.

    The ProvidedResource.transport is required.
    """

    artifact: str
    ipv4_address: str
    resource: ProvidedResource


DATATYPE_MAP = {
    DataType.BOOLEAN: bool,
    DataType.INTEGER: int,
    DataType.NUMBER: float,
    DataType.NULL: None,
    DataType.STRING: str,
}


def _schema_to_model(
    prefix: str, schema: Schema, settings: list[ProvidedResourceSetting], model_name: str
) -> type[ResourceInstance]:
    type = schema.type or DataType.OBJECT
    if type == DataType.NULL:
        raise ValueError()

    if type == DataType.OBJECT:
        fields = {}
        required = schema.required or []
        properties = schema.properties or {}
        for prop_name, prop in properties.items():
            if not isinstance(prop, Schema):
                continue

            if prop.type == DataType.OBJECT:
                raise ValueError("NYI")
                # pt = _schema_to_model(prop, "")
            elif isinstance(prop.type, list):
                # No idea what to do here
                pt = None
            else:
                pt = DATATYPE_MAP.get(prop.type)

            field = Field(description=prop.description, title=prop.title)
            if pt is not None and prop_name not in required:
                pt |= None
                field.default = None

            fields[prop_name] = Annotated[pt, field]

        for setting in settings:
            # Create alias field for each setting to change its injected name.
            alias_name = setting.name + "-alias"
            fields[alias_name] = Annotated[
                str | None, Field(description=f'Alias the "{setting.name}" envvar.', default=None)
            ]

        return create_model(model_name, **fields, __base__=ResourceInstance)

    else:
        raise ValueError("NYI")


class ResourceProviderStatus(StrEnum):
    """Statuses for a Resource Provider.

    - `UNAVAILABLE`: Requests will not be accepted.
    - `STARTING`: Starting up and requests will not yet be accepted.
    - `AVAILABLE`: Accepting requests.
    - `TERMINATING`: Shutting down and requests will not be accepted.
    """

    UNAVAILABLE = auto()
    """Requests will not be accepted."""
    STARTING = auto()
    """Starting up and requests will not yet be accepted."""
    AVAILABLE = auto()
    """Accepting requests."""
    TERMINATING = auto()
    """Shutting down and requests will not be accepted."""


class ResourceStatus(StrEnum):
    """Statuses for an individual Resource.

    - `PROVISIONING`: Resource is currently being provisioned and is not yet available for use.
    - `AVAILABLE`: Resource is available and is available for use.
    - `UNHEALTHY`: Resource exists but may not be available for use.
    - `DESTROYING`: Resource exists but is currently being destroyed.
    """

    PROVISIONING = auto()
    """Resource is currently being provisioned and is not yet available for use."""
    AVAILABLE = auto()
    """Resource is available and is available for use."""
    UNHEALTHY = auto()
    """Resource should exist but may not be available for use."""
    DESTROYING = auto()
    """Resource exists but is currently being destroyed."""


class ResourceAccess(StrEnum):
    """Access levels for a Resource.

    - `NONE`: Resource cannot be accessed.
    - `READ`: Resource can only be read from.
    - `WRITE`: Resource can be read from and written to, but not altered or removed.
    - `OWNER`: Resource can be read from, written to, altered, and removed.
    """

    NONE = auto()
    """Resource cannot be accessed."""
    READ = auto()
    """Resource can only be read from."""
    WRITE = auto()
    """Resource can be read from and written to, but not altered or removed."""
    OWNER = auto()
    """Resource can be read from, written to, altered, and removed."""


class ResourceRequirementInstance(ResourceInstance):
    model_config = {"extra": "allow"}

    alias: Annotated[dict[str, Annotated[str, AliasField]], Field()] = {}


class ResourceRequirement(BaseOneOfModel):
    """Requirement for a Resource.

    Shorthand definitions possible when no required data and no aliases wanted:
    ```yaml
    project: resource
    ```

    Complete definition when requirement requires data or for aliasing:
    ```yaml
    project:
        resource:
            field: burger
            alias:
                field: ALIASED_FIELD
    ```
    """

    model_config = {"extra": "allow"}

    __pydantic_extra__: dict[str, str | dict[str, ResourceRequirementInstance]]

    @property
    def project_name(self) -> str:
        return self.which()

    @property
    def resource_name(self) -> str:
        if self.__pydantic_extra__:
            for resources in self.__pydantic_extra__.values():
                if isinstance(resources, dict):
                    for resource_name in resources:
                        return resource_name

                    raise ValueError(self.__pydantic_extra__)

                return resources

        raise Exception(self.__pydantic_extra__)

    @property
    def resource_instance(self) -> ResourceRequirementInstance:
        if self.__pydantic_extra__:
            for resources in self.__pydantic_extra__.values():
                if isinstance(resources, dict):
                    for resource_instance in resources.values():
                        return resource_instance

                    raise ValueError(self.__pydantic_extra__)

                return ResourceRequirementInstance()

        raise Exception(self.__pydantic_extra__)
