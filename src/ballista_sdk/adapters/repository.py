from collections.abc import AsyncIterable, Collection
from typing import Protocol

from ballista_sdk.api.v1 import Artifact, ArtifactType, Bolt, Environment

from .primitives import ArtifactReference, BoltReference, ProjectReference


class BoltRepository[E: Environment = Environment](Protocol):
    """Stores Bolts and Artifacts."""

    @property
    def name(self) -> str:
        """Unique name of the adapter."""
        ...

    async def deploy(self, environment: E, bolt: Bolt, *, wait: bool = False):
        """Deploy a Bolt to the specified Environment.

        Params:
            wait: Block and wait for Bolt to register as healthy.

        Raises:
            BoltArtifactTypesUnavailable: No Artifacts had fulfilled ArtifactTypes.
        """
        ...

    def list_artifacts(
        self,
        environment: E,
        *,
        project_names: Collection[str] | None = None,
        artifact_names: Collection[str] | None = None,
        buildable: bool | None = None,
        executable: bool | None = None,
    ) -> AsyncIterable[ArtifactReference]:
        """List `ArtifactReference`s from the specified `Environment`."""
        ...

    def list_artifact_types(self, environment: E) -> AsyncIterable[ArtifactType]:
        """List `ArtifactType`s available in the specified `Environment`."""
        ...

    def list_bolts(
        self, environment: E, *, project_names: Collection[str] | None = None
    ) -> AsyncIterable[BoltReference]:
        """List `BoltReference`s from the specified `Environment`."""
        ...

    def list_projects(
        self, environment: E, *, project_names: Collection[str] | None = None
    ) -> AsyncIterable[ProjectReference]:
        """List `ProjectReference`s from the specified `Environment`."""
        ...

    async def remove(self, environment: E, bolt: Bolt, *, wait: bool = False):
        """Remove a `Bolt` from the specified `Environment`."""
        ...

    async def resolve_artifact_reference(self, environment: E, artifact_ref: ArtifactReference) -> Artifact:
        """Resolves a reference to an Artifact in the specified Environment, returning the Artifact.

        :raises UnknownArtifact: Artifact cannot be found.
        """
        ...

    async def resolve_bolt_reference(self, environment: E, bolt_ref: BoltReference) -> Bolt:
        """Resolves a reference to a Bolt in the specified Environment, returning the Bolt.

        :raises UnknownBolt: Bolt cannot be found.
        """
        ...
