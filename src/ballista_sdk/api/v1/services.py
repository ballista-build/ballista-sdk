from enum import StrEnum
from typing import Annotated

from pydantic import BaseModel, Field

from .common import AliasField, BaseNamedModel, BaseOneOfModel


class ServiceType(StrEnum):
    GRPC = "grpc"
    HTTP = "http"
    TCP = "tcp"


class ProvidedService(BaseNamedModel):
    """A network-connected port with unique identifier that is provided by an Artifact."""

    grpc: Annotated[int | None, Field(description="GRPC service available on specified port.")] = None
    http: Annotated[int | None, Field()] = None
    tcp: Annotated[int | None, Field()] = None
    use_tls: Annotated[bool, Field(description="Indicates connection should use TLS.")] = False

    @property
    def service_path(self) -> str | None:
        if self.http:
            return ""

        return None

    @property
    def service_port(self) -> int:
        if port := self.grpc or self.http or self.tcp:
            return port

        raise ValueError()

    @property
    def service_type(self) -> ServiceType:
        if self.grpc:
            return ServiceType.GRPC
        elif self.http:
            return ServiceType.HTTP
        elif self.tcp:
            return ServiceType.TCP

        raise ValueError()


class VirtualProvidedService(BaseModel):
    """A static IPv4 address for a ProvidedService, pretending to be executed in an Artifact. The address is expected to be an external address."""

    artifact: str
    ipv4_address: str
    # TODO: IPV6 someday
    # ipv6_address: str
    service: ProvidedService


class ServiceAliases(BaseModel):
    host: Annotated[str | None, AliasField] = None
    path: Annotated[str | None, AliasField] = None
    port: Annotated[str | None, AliasField] = None
    use_tls: Annotated[str | None, AliasField] = None


class ServiceInstance(BaseModel):
    alias: Annotated[ServiceAliases, Field(default_factory=ServiceAliases)]


class ServiceRequirement(BaseOneOfModel):
    """Requirement for a ProvidedService.

    Short-hand definition:
    ```yaml
    project:
        artifact: service
    ```

    Complete definition allows aliasing:
    ```yaml
    project:
        artifact:
            service:
                alias:
                    host: ALIASED_HOST
                    path: ALIASED_PATH
                    port: ALIASED_PORT
                    use_tls: ALIASED_USE_TLS
    ```
    """

    model_config = {"extra": "allow"}

    __pydantic_extra__: dict[str, dict[str, dict[str, ServiceInstance] | str]]
    """Project Name -> Artifact Name -> Service Name"""

    @property
    def project_name(self) -> str:
        return self.which()

    @property
    def artifact_name(self) -> str:
        if self.__pydantic_extra__:
            for artifacts in self.__pydantic_extra__.values():
                for artifact_name in artifacts:
                    return artifact_name

        raise ValueError(self.__pydantic_extra__)

    @property
    def service_name(self) -> str:
        if self.__pydantic_extra__:
            for artifacts in self.__pydantic_extra__.values():
                for services in artifacts.values():
                    if isinstance(services, dict):
                        for service_name in services:
                            return service_name
                        raise ValueError(self.__pydantic_extra__)

                    return services

        raise ValueError(self.__pydantic_extra__)

    @property
    def service_instance(self) -> ServiceInstance:
        if self.__pydantic_extra__:
            for artifacts in self.__pydantic_extra__.values():
                for services in artifacts.values():
                    if isinstance(services, dict):
                        for service in services.values():
                            return service

                        raise ValueError(self.__pydantic_extra__)

                    return ServiceInstance()

        raise ValueError(self.__pydantic_extra__)
