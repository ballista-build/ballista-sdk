from typing import Any, Literal

from pydantic import BaseModel


class DockerComposeServiceVolume(BaseModel):
    source: str | None = None
    target: str
    tmpfs: dict | None = None
    type: Literal["bind", "volume", "tmpfs", "npipe"]
    volume: dict | None = None


class DockerComposeService(BaseModel):
    build: dict[str, Any] = {}
    configs: list[str] = []
    container_name: str | None = None
    depends_on: dict[str, dict[str, str]] = {}
    deploy: dict[str, Any] = {}
    develop: dict[str, Any] = {}
    environment: dict[str, str] = {}
    env_file: list[dict] = []
    extra_hosts: dict[str, str] = {}
    healthcheck: dict[str, Any] = {}
    image: str | None = None
    networks: dict[str, dict] = {}
    provider: dict[str, Any] = {}
    ports: list[dict[str, Any]] = []
    secrets: list[str] = []
    volumes: list[DockerComposeServiceVolume] = []


class DockerComposeProjectVolume(BaseModel):
    driver: str
    labels: dict[str, str] = {}
    name: str
    """Unique volume name."""


class DockerComposeProject(BaseModel):
    configs: dict[str, Any] = {}
    name: str
    networks: dict[str, dict[str, Any]]
    secrets: dict[str, Any] = {}
    services: dict[str, DockerComposeService] = {}
    volumes: dict[str, DockerComposeProjectVolume] = {}


class DockerComposeExtensionCommandParameters(BaseModel):
    default: bool | int | str | None = None
    description: str
    enum: str | None = None
    name: str
    required: bool
    type: Literal["boolean", "integer", "string"]


class DockerComposeExtensionCommand(BaseModel):
    parameters: list[DockerComposeExtensionCommandParameters]


class DockerComposeExtensionMetadata(BaseModel):
    description: str
    down: DockerComposeExtensionCommand
    pull: DockerComposeExtensionCommand | None = None
    stop: DockerComposeExtensionCommand | None = None
    up: DockerComposeExtensionCommand


class DockerComposeExtensionMessage(BaseModel):
    """Message from a docker compose extension."""

    type: Literal[
        "info", "error", "setenv", "rawsetenv", "debug", "get-service-config", "get-relay-info", "publish-endpoint"
    ]
    message: str
