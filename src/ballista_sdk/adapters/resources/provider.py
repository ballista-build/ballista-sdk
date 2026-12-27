"""Interface for Resource Providers."""

from collections.abc import AsyncIterable
from typing import Protocol

from ballista_sdk.adapters.primitives import ArtifactReference
from ballista_sdk.api.v1 import (
    Environment,
    ResourceAccess,
    ResourceInstance,
    ResourceProviderStatus,
    ResourceStatus,
    SettingValue,
)


class ResourceProvider[R: ResourceInstance = ResourceInstance](Protocol):
    """Interface for lifecycle management of a single ProvidedResource."""

    async def get_status(self, environment: Environment) -> tuple[ResourceProviderStatus, str | None]:
        """Get the status and optional explanation of the ResourceProvider itself.

        Raises:
            ProvidedResourceException: Resource provider status could not be retrieved.
        """

    def list_resources(
        self,
        environment: Environment,
        artifact_ref: ArtifactReference,
        *,
        page_number: int,
        page_size: int,
        resource: R | None = None,
        minimum_access: ResourceAccess = ResourceAccess.NONE,
    ) -> AsyncIterable[tuple[R, ResourceAccess, ResourceStatus, str | None]]:
        """List the Resources an Artifact has access to. By default, all Resources available to the Artifact are listed.

        Returns:
            An async iterable of tuples containing the Resource, access level, status, and an optional status message.

        Raises:
            ProvidedResourceException: Resources could not be listed.
        """

    async def get_resource_status(
        self,
        environment: Environment,
        artifact_ref: ArtifactReference,
        resource: R,
    ) -> tuple[ResourceAccess, ResourceStatus, str | None]:
        """Get the access level, status, and optional status explanation of a specific Resource.

        Raises:
            ResourceNotFound: Resource could not be found to check.
            ProvidedResourceException: Resource status could not be retrieved.
        """

    async def provision_resource(
        self,
        environment: Environment,
        artifact_ref: ArtifactReference,
        resource: R,
    ) -> tuple[ResourceAccess, dict[str, SettingValue], dict[str, SettingValue]]:
        """Provisions a resource for use by the specified Artifact.

        Access is expected to be `OWNER`, `WRITE`, or `READ`.

        Returns:
            A tuple containing the `ResourceAccess` granted to the artifact, a dict of configs, and a dict of secrets.

        Raises:
            ResourceAlreadyExists: Resource already exists and can't be provisioned.
            ProvidedResourceException: Resource could not be provisioned.
        """

    async def triggers_reprovision(
        self,
        environment: Environment,
        artifact_ref: ArtifactReference,
        resource: R,
    ) -> bool:
        """Checks if updating the resource would cause it to be reprovisioned.

        Resource can be checked while it is `PROVISIONING`, `AVAILABLE`, or `UNHEALTHY`.

        Returns:
            A bool indicating if the update would cause a reprovision.

        Raises:
            ResourceNotFound: Resource could not be found to check.
            ProvidedResourceException: Resource could not be checked.
        """

    async def update_resource(
        self,
        environment: Environment,
        artifact_ref: ArtifactReference,
        resource: R,
    ) -> tuple[ResourceAccess, dict[str, SettingValue], dict[str, SettingValue]]:
        """Updates an existing resource. If the requirement changes are substantial, triggers a re-provisioning. `triggers_reprovision` returns if such an update would cause a reprovision.

        Resource can be updated while it is `PROVISIONING`, `AVAILABLE`, or `UNHEALTHY`.

        Raises:
            ResourceNotFound: Resource could not be found to update.
            ProvidedResourceException: Resource could not be updated.
        """

    # TODO: These need to be implemented and defined before a true cross Environment replication is possible.
    #     async def backup_resource(self):
    #         pass
    #
    #     async def restore_resource(self):
    #         pass

    async def destroy_resource(
        self,
        environment: Environment,
        artifact_ref: ArtifactReference,
        resource: R,
        *,
        force: bool = False,
    ):
        """Destroys an existing resource.

        Resource can be destroyed while it is `PROVISIONING`, `AVAILABLE`, or `UNHEALTHY`.

        Args:
            environment: `Environment` artifact is executed.
            artifact_ref: `ArtifactReference` that has access to the resource.
            resource: Resource to destroy.
            force: When `True`, a found Resource's status and dependent artifacts are ignored.

        Raises:
            ResourceNotFound: Resource could not be found to destroy.
            ResourceHasDependents: Resource has dependent artifacts and cannot be destroyed.
        """
