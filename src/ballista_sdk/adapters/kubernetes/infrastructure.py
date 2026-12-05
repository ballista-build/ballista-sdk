from __future__ import annotations

import logging
from collections.abc import Collection
from dataclasses import dataclass, field
from typing import Literal

from kubernetes import client, config, utils
from kubernetes.client.api_client import ApiClient
from kubernetes.client.exceptions import ApiException
from pydantic import ValidationError

from ballista_sdk.adapters.exceptions import (
    ArtifactNotFound,
    BoltNotFound,
    ProvidedResourceNotFound,
    ProvidedServiceNotFound,
)
from ballista_sdk.adapters.infrastructure import resolve_artifact_requirements
from ballista_sdk.adapters.primitives import (
    ArtifactReference,
    BoltReference,
    ProjectReference,
    ProvidedResourceReference,
    ProvidedServiceReference,
    ResolvedProvidedResource,
    ResolvedProvidedService,
)
from ballista_sdk.adapters.resources.transports import (
    ResourceProviderTransport,
    RESTResourceProviderTransport,
)
from ballista_sdk.api.v1 import (
    Artifact,
    ArtifactType,
    Bolt,
    BoltProvides,
    DefaultExecutionParameters,
    Environment,
    EnvironmentTier,
    ExecutionParameters,
    ExternalizedServiceParameters,
    ProvidedService,
    ResourceRequirement,
    ResourceStatus,
    ServiceRequirement,
    ServiceType,
)

from . import primitives
from .environments import KubernetesAPIEnvironment, get_environment_apiclient, get_environment_config
from .generation import (
    KubernetesInfrastructureAdapter,
    generate_bolt_kubernetes_namespace,
    generate_environment_labels,
)
from .settings import KubernetesAPIConfigsAdapter, KubernetesAPISecretsAdapter

LOGGER = logging.getLogger("ballista")


@dataclass
class KubernetesAPIInfrastructureAdapter(KubernetesInfrastructureAdapter[KubernetesAPIEnvironment]):
    """KubernetesInfrastructureAdapter that communicates directly via the Kubernetes API."""

    _configs_adapter: KubernetesAPIConfigsAdapter = field(default_factory=KubernetesAPIConfigsAdapter, init=False)
    _secrets_adapter: KubernetesAPISecretsAdapter = field(default_factory=KubernetesAPISecretsAdapter, init=False)

    _kubeconfig_file: str | None = None
    """Kubeconfig file path. Kinda hokey but better than nothing."""

    _kubeconfig_context: str | None = None

    @property
    def name(self) -> Literal["kubernetes-api"]:
        return "kubernetes-api"

    @property
    def configs_adapter(self) -> KubernetesAPIConfigsAdapter:
        return self._configs_adapter

    @property
    def secrets_adapter(self) -> KubernetesAPISecretsAdapter:
        return self._secrets_adapter

    async def _get_api_client(self, environment: KubernetesAPIEnvironment) -> ApiClient:
        return get_environment_apiclient(environment)

    async def deploy(self, environment: KubernetesAPIEnvironment, bolt: Bolt, *, wait: bool = False):
        resource_providers, service_providers = await resolve_artifact_requirements(self, environment, bolt)

        environment_config = get_environment_config(environment)

        execution_parameters = await self.get_execution_parameters(environment, bolt)

        bolt_resources, all_artifact_resources = self.generate_bolt_resources(
            bolt=bolt,
            environment=environment,
            environment_config=environment_config,
            execution_parameters=execution_parameters,
            resource_providers=resource_providers,
            service_providers=service_providers,
        )

        api_client = await self._get_api_client(environment)

        namespace = generate_bolt_kubernetes_namespace(environment, environment_config, bolt)

        if environment_config.ensure_namespaces:
            self._ensure_namespace_exists(environment, api_client, namespace)

        for resource in bolt_resources + [
            resource for artifact_resources in all_artifact_resources.values() for resource in artifact_resources
        ]:
            try:
                utils.create_from_dict(api_client, resource, namespace=namespace, apply=True)
            except Exception:
                LOGGER.exception("Error applying resource.")

    async def _get_initial_execution_parameters(self) -> DefaultExecutionParameters:
        return DefaultExecutionParameters()

    async def get_execution_parameters(self, environment: KubernetesAPIEnvironment, bolt: Bolt) -> ExecutionParameters:
        return await self._get_execution_parameters(
            await self._get_api_client(environment), environment, project_names=[bolt.project]
        )

    async def _get_execution_parameters(
        self,
        api_client: ApiClient,
        environment: KubernetesAPIEnvironment,
        *,
        project_names: Collection[str] | None = None,
        artifact_names: Collection[str] | None = None,
        service_names: Collection[str] | None = None,
    ) -> ExecutionParameters:
        corev1_api = client.CoreV1Api(api_client=api_client)
        appsv1_api = client.AppsV1Api(api_client=api_client)
        networkingv1_api = client.NetworkingV1Api(api_client=api_client)

        # Get initial from somewhere
        initial = await self._get_initial_execution_parameters()
        execution_parameters = ExecutionParameters(initial=initial)

        environment_label_selector = ",".join(
            [
                f"{primitives.METADATA_LABEL_APP_MANAGED_BY}={primitives.METADATA_MANAGED_BY}",
                f"{primitives.METADATA_LABEL_ENVIRONMENT}={environment.name}",
            ]
        )

        # Environment parameters are on Namespaces
        namespace_response = corev1_api.list_namespace(label_selector=environment_label_selector)
        for namespace in namespace_response.items:
            if not namespace.metadata or not namespace.metadata.labels or not namespace.metadata.annotations:
                continue

            metadata_labels = namespace.metadata.labels
            environment_name = metadata_labels.get(primitives.METADATA_LABEL_ENVIRONMENT)
            annotation = namespace.metadata.annotations.get(primitives.METADATA_ANNOTATION_DEFAULT_EXECUTION_PARAMETERS)
            if not environment_name or not annotation:
                continue

            try:
                default_execution_parameters = DefaultExecutionParameters.model_validate_json(annotation)
                execution_parameters.environments[environment_name] = default_execution_parameters
            except ValidationError:
                pass

        if project_names:
            project_label_selector = ",".join(
                [environment_label_selector, f"{primitives.METADATA_LABEL_APP_PART_OF} in ({','.join(project_names)})"]
            )
        else:
            project_label_selector = f"{environment_label_selector},{primitives.METADATA_LABEL_APP_PART_OF}"

        # TODO: Nothing for Project parameters

        if artifact_names:
            artifact_label_selector = (
                f"{project_label_selector},{primitives.METADATA_LABEL_APP_NAME} in ({','.join(artifact_names)})"
            )
        else:
            artifact_label_selector = f"{project_label_selector},{primitives.METADATA_LABEL_APP_NAME}"

        # Artifact parameters are on Deployments
        deployment_response = appsv1_api.list_deployment_for_all_namespaces(label_selector=artifact_label_selector)
        for deployment in deployment_response.items:
            if not deployment.metadata or not deployment.metadata.labels or not deployment.metadata.annotations:
                continue

            metadata_labels = deployment.metadata.labels
            artifact_environment_name = metadata_labels.get(primitives.METADATA_LABEL_ENVIRONMENT)
            artifact_project_name = metadata_labels.get(primitives.METADATA_LABEL_APP_PART_OF)
            artifact_name = metadata_labels.get(primitives.METADATA_LABEL_APP_NAME)
            annotation = deployment.metadata.annotations.get(
                primitives.METADATA_ANNOTATION_DEFAULT_EXECUTION_PARAMETERS
            )
            if not artifact_environment_name or not artifact_project_name or not artifact_name or not annotation:
                continue

            try:
                default_execution_parameters = DefaultExecutionParameters.model_validate_json(annotation)
                execution_parameters.artifacts[(artifact_environment_name, artifact_project_name, artifact_name)] = (
                    default_execution_parameters
                )
            except ValidationError:
                pass

        # List all appropriate Ingresses; this is where explicit ExternalizedService data is.
        ingress_response = networkingv1_api.list_ingress_for_all_namespaces(label_selector=artifact_label_selector)
        for ingress in ingress_response.items:
            if not ingress.metadata or not ingress.metadata.labels or not ingress.metadata.annotations:
                continue

            metadata_labels = ingress.metadata.labels
            artifact_environment_name = metadata_labels.get(primitives.METADATA_LABEL_ENVIRONMENT)
            artifact_project_name = metadata_labels.get(primitives.METADATA_LABEL_APP_PART_OF)
            artifact_name = metadata_labels.get(primitives.METADATA_LABEL_APP_NAME)
            artifact_service_name = metadata_labels.get(primitives.METADATA_LABEL_SERVICE)
            annotation = ingress.metadata.annotations.get(primitives.METADATA_ANNOTATION_EXTERNALIZED_SERVICE)
            if (
                not artifact_environment_name
                or not artifact_project_name
                or not artifact_name
                or not artifact_service_name
                or not annotation
            ):
                continue

            if service_names and artifact_service_name in service_names:
                continue

            try:
                externalized_service = ExternalizedServiceParameters.model_validate_json(annotation)
                execution_parameters.external_services[
                    (artifact_environment_name, artifact_project_name, artifact_name, artifact_service_name)
                ] = externalized_service
            except ValidationError:
                pass

        # Volumes are stuffed in PVCs
        return execution_parameters

    def get_development_environment(self, name: str, title: str) -> KubernetesAPIEnvironment:
        """Get a KubernetesAPIEnvironment suited for development."""

        return KubernetesAPIEnvironment(
            name=name,
            tier=EnvironmentTier.DEVELOPMENT,
            title=title,
            kubeconfig_file=self._kubeconfig_file,
            kubeconfig_context=self._kubeconfig_context,
        )

    async def interact(self, environment: KubernetesAPIEnvironment, bolt: Bolt):
        raise NotImplementedError("No interactive session support.")

    async def list_artifacts(
        self,
        environment: KubernetesAPIEnvironment,
        *,
        project_names: Collection[str] | None = None,
        artifact_names: Collection[str] | None = None,
        buildable: bool | None = None,
        executable: bool | None = None,
    ) -> list[ArtifactReference]:
        artifacts = []
        labels = [
            f"{primitives.METADATA_LABEL_APP_MANAGED_BY}={primitives.METADATA_MANAGED_BY}",
            f"{primitives.METADATA_LABEL_ENVIRONMENT}={environment.name}",
        ]

        if project_names:
            labels.append(f"{primitives.METADATA_LABEL_APP_PART_OF} in ({','.join(project_names)})")
        if artifact_names:
            labels.append(f"{primitives.METADATA_LABEL_APP_NAME} in ({','.join(artifact_names)})")

        api_client = await self._get_api_client(environment)

        api = client.AppsV1Api(api_client)
        deployments = api.list_deployment_for_all_namespaces(label_selector=",".join(labels))

        for deployment in deployments.items:
            if not deployment.metadata or not deployment.metadata.labels:
                continue

            artifact_reference = _get_artifact_reference_from_metadata(deployment.metadata)
            if not artifact_reference:
                continue

            if buildable is not None:
                pass
            if executable is not None:
                pass

            artifacts.append(artifact_reference)

        return artifacts

    async def list_artifact_types(self, environment: KubernetesAPIEnvironment) -> list[ArtifactType]:
        return [ArtifactType(name="docker_image", title="Docker Image")]

    async def list_bolts(
        self,
        environment: KubernetesAPIEnvironment,
        *,
        project_names: Collection[str] | None = None,
    ) -> list[BoltReference]:
        bolts = set()

        labels = [
            f"{primitives.METADATA_LABEL_APP_MANAGED_BY}={primitives.METADATA_MANAGED_BY}",
            f"{primitives.METADATA_LABEL_ENVIRONMENT}={environment.name}",
        ]

        if project_names:
            labels.append(f"{primitives.METADATA_LABEL_APP_PART_OF} in ({','.join(project_names)})")

        api_client = await self._get_api_client(environment)

        api = client.AppsV1Api(api_client)
        deployments = api.list_deployment_for_all_namespaces(label_selector=",".join(labels))

        for deployment in deployments.items:
            if not deployment.metadata or not deployment.metadata.labels or not deployment.metadata.annotations:
                continue

            project_name = deployment.metadata.labels.get(primitives.METADATA_LABEL_APP_PART_OF)
            version = deployment.metadata.labels.get(primitives.METADATA_LABEL_APP_VERSION)
            if not project_name or not version:
                continue

            bolt = BoltReference(project_name=project_name, version=version)
            bolts.add(bolt)

        return list(bolts)

    async def list_environments(self) -> list[KubernetesAPIEnvironment]:
        environments = []

        api_client = config.new_client_from_config(
            config_file=self._kubeconfig_file,
            context=self._kubeconfig_context,
            persist_config=(self._kubeconfig_file is None),
        )

        # TODO: We don't have an Environment type, so use Namespace with labels for now.
        corev1_api = client.CoreV1Api(api_client=api_client)
        namespace_response = corev1_api.list_namespace(
            label_selector=f"{primitives.METADATA_LABEL_APP_MANAGED_BY}={primitives.METADATA_MANAGED_BY},{primitives.METADATA_LABEL_ENVIRONMENT},{primitives.METADATA_LABEL_ENVIRONMENT_TIER}",
        )

        for namespace in namespace_response.items:
            if not namespace.metadata or not namespace.metadata.labels or not namespace.metadata.annotations:
                continue

            environment_name = namespace.metadata.labels.get(primitives.METADATA_LABEL_ENVIRONMENT)
            environment_tier = namespace.metadata.labels.get(primitives.METADATA_LABEL_ENVIRONMENT_TIER)
            annotation = namespace.metadata.annotations.get(primitives.METADATA_ANNOTATION_ENVIRONMENT)

            if not environment_name or not environment_tier or not annotation:
                continue

            try:
                environment = Environment.model_validate_json(annotation)

                environments.append(
                    KubernetesAPIEnvironment(
                        name=environment.name,
                        tier=environment.tier,
                        title=environment.title,
                        kubeconfig_file=self._kubeconfig_file,
                        kubeconfig_context=self._kubeconfig_context,
                    )
                )

            except ValidationError:
                raise

        return environments

    async def list_projects(
        self, environment: KubernetesAPIEnvironment, *, project_names: Collection[str] | None = None
    ) -> list[ProjectReference]:
        projects: set[ProjectReference] = set()

        labels = [
            f"{primitives.METADATA_LABEL_APP_MANAGED_BY}={primitives.METADATA_MANAGED_BY}",
            f"{primitives.METADATA_LABEL_ENVIRONMENT}={environment.name}",
        ]

        if project_names:
            labels.append(f"{primitives.METADATA_LABEL_APP_PART_OF} in ({','.join(project_names)})")

        api_client = await self._get_api_client(environment)

        # 1:1 ExecutableArtifact:Deployment
        api = client.AppsV1Api(api_client)
        deployments = api.list_deployment_for_all_namespaces(label_selector=",".join(labels))

        for deployment in deployments.items:
            if not deployment.metadata or not deployment.metadata.labels:
                continue

            metadata_labels = deployment.metadata.labels
            project_name = metadata_labels.get(primitives.METADATA_LABEL_APP_PART_OF)

            if not project_name:
                continue

            projects.add(ProjectReference(project_name=project_name))

        return list(projects)

    async def list_provided_resources(
        self,
        environment: KubernetesAPIEnvironment,
        *,
        project_names: Collection[str] | None = None,
        artifact_names: Collection[str] | None = None,
        resource_names: Collection[str] | None = None,
    ) -> list[ResolvedProvidedResource]:
        """List Provided Resources and the providing ArtifactIDReference in the specified Environment."""
        provided_resources = []

        labels = [
            f"{primitives.METADATA_LABEL_APP_MANAGED_BY}={primitives.METADATA_MANAGED_BY}",
            f"{primitives.METADATA_LABEL_ENVIRONMENT}={environment.name}",
        ]

        if project_names:
            labels.append(f"{primitives.METADATA_LABEL_APP_PART_OF} in ({','.join(project_names)})")
        if artifact_names:
            labels.append(f"{primitives.METADATA_LABEL_APP_NAME} in ({','.join(artifact_names)})")
        # Always look for any resource as we can't attach individual Resources until we get CRDs
        labels.append(primitives.METADATA_LABEL_RESOURCES)

        api_client = await self._get_api_client(environment)
        api = client.AppsV1Api(api_client)

        # TODO: To support VirtualProvidedResources, we will need a different place to store the information for Resources.
        for deployment in api.list_deployment_for_all_namespaces(label_selector=",".join(labels)).items:
            if not deployment.metadata or not deployment.metadata.labels or not deployment.metadata.annotations:
                continue

            artifact_reference = _get_artifact_reference_from_metadata(deployment.metadata)
            # We need to decode the entire Artifact JSON to get the ProvidedResources YIKES
            annotation = deployment.metadata.annotations.get(primitives.METADATA_ANNOTATION_ARTIFACT)
            if not artifact_reference or not annotation:
                continue

            try:
                artifact = Artifact.model_validate_json(annotation)
                if not artifact.execution or not artifact.execution.provides.resources:
                    continue

                for provided_resource in artifact.execution.provides.resources:
                    if not resource_names or provided_resource.name in resource_names:
                        provided_resources.append(
                            ResolvedProvidedResource(
                                provided_resource=provided_resource, artifact_reference=artifact_reference
                            )
                        )
            except ValidationError:
                pass

        return provided_resources

    async def list_provided_services(
        self,
        environment: KubernetesAPIEnvironment,
        *,
        project_names: Collection[str] | None = None,
        artifact_names: Collection[str] | None = None,
        service_names: Collection[str] | None = None,
        service_types: Collection[ServiceType] | None = None,
        externalized: bool | None = None,
    ) -> list[ResolvedProvidedService]:
        provided_services = []

        labels = [
            f"{primitives.METADATA_LABEL_APP_MANAGED_BY}={primitives.METADATA_MANAGED_BY}",
            f"{primitives.METADATA_LABEL_ENVIRONMENT}={environment.name}",
        ]

        if project_names:
            labels.append(f"{primitives.METADATA_LABEL_APP_PART_OF} in ({','.join(project_names)})")
        if artifact_names:
            labels.append(f"{primitives.METADATA_LABEL_APP_NAME} in ({','.join(artifact_names)})")
        if service_names:
            labels.append(f"{primitives.METADATA_LABEL_SERVICE} in ({','.join(service_names)})")
        else:
            labels.append(primitives.METADATA_LABEL_SERVICE)

        api_client = await self._get_api_client(environment)
        api = client.CoreV1Api(api_client)

        if externalized:
            execution_parameters = await self._get_execution_parameters(
                api_client,
                environment,
                project_names=project_names,
                artifact_names=artifact_names,
                service_names=service_names,
            )
        else:
            execution_parameters = None

        # TODO: To support VirtualProvidedServices, we will need a different place to store the information for Services.
        for service in api.list_service_for_all_namespaces(label_selector=",".join(labels)).items:
            if not service.metadata or not service.metadata.labels or not service.metadata.annotations:
                continue

            artifact_reference = _get_artifact_reference_from_metadata(service.metadata)
            annotation = service.metadata.annotations.get(primitives.METADATA_ANNOTATION_SERVICE)
            if not artifact_reference or not annotation:
                continue

            try:
                provided_service = ProvidedService.model_validate_json(annotation)
                if execution_parameters:
                    service_params = execution_parameters.external_service_params_by_name(
                        environment.name,
                        artifact_reference.project_name,
                        artifact_reference.artifact_name,
                        provided_service.name,
                    )
                    if not service_params.host:
                        continue

                    host = service_params.host

                else:
                    host = f"{service.metadata.name}.{service.metadata.namespace}.svc.cluster.local"

                provided_services.append(
                    ResolvedProvidedService(
                        provided_service=provided_service,
                        artifact_reference=artifact_reference,
                        host=host,
                    )
                )
            except ValidationError:
                pass

        return provided_services

    async def list_resource_requirements(
        self,
        environment: KubernetesAPIEnvironment,
        *,
        project_names: Collection[str] | None = None,
        artifact_names: Collection[str] | None = None,
        resource_project_names: Collection[str] | None = None,
        resource_names: Collection[str] | None = None,
        resource_statuses: Collection[ResourceStatus] | None = None,
    ) -> list[tuple[ArtifactReference, ProvidedResourceReference, ResourceStatus]]:
        resources_required = []

        labels = [
            f"{primitives.METADATA_LABEL_APP_MANAGED_BY}={primitives.METADATA_MANAGED_BY}",
            f"{primitives.METADATA_LABEL_ENVIRONMENT}={environment.name}",
        ]

        if project_names:
            labels.append(f"{primitives.METADATA_LABEL_APP_PART_OF} in ({','.join(project_names)})")
        if artifact_names:
            labels.append(f"{primitives.METADATA_LABEL_APP_NAME} in ({','.join(artifact_names)})")

        api_client = await self._get_api_client(environment)

        api = client.AppsV1Api(api_client)
        deployments = api.list_deployment_for_all_namespaces(label_selector=",".join(labels))

        for deployment in deployments.items:
            if not deployment.metadata or not deployment.metadata.labels or not deployment.metadata.annotations:
                continue

            artifact_reference = _get_artifact_reference_from_metadata(deployment.metadata)
            annotation = deployment.metadata.annotations.get(primitives.METADATA_ANNOTATION_ARTIFACT)
            if not artifact_reference or not annotation:
                continue

            try:
                artifact = Artifact.model_validate_json(annotation)
                if not artifact.execution or not artifact.execution.requires.resources:
                    continue

                for resource_requirement in artifact.execution.requires.resources:
                    if resource_project_names and resource_requirement.project_name not in resource_project_names:
                        continue

                    if resource_names and resource_requirement.resource_name not in resource_names:
                        continue

                    resources_required.append(
                        (
                            artifact_reference,
                            ProvidedResourceReference(
                                project_name=resource_requirement.project_name,
                                resource_name=resource_requirement.resource_name,
                            ),
                            ResourceStatus.AVAILABLE,
                        )
                    )
            except ValidationError:
                pass

        return resources_required

    async def list_service_requirements(
        self,
        environment: KubernetesAPIEnvironment,
        *,
        project_names: Collection[str] | None = None,
        artifact_names: Collection[str] | None = None,
        service_project_names: Collection[str] | None = None,
        service_artifact_names: Collection[str] | None = None,
        service_names: Collection[str] | None = None,
        service_types: Collection[ServiceType] | None = None,
    ) -> list[tuple[ArtifactReference, ProvidedServiceReference]]:
        services_required = []

        labels = [
            f"{primitives.METADATA_LABEL_APP_MANAGED_BY}={primitives.METADATA_MANAGED_BY}",
            f"{primitives.METADATA_LABEL_ENVIRONMENT}={environment.name}",
        ]

        if project_names:
            labels.append(f"{primitives.METADATA_LABEL_APP_PART_OF} in ({','.join(project_names)})")
        if artifact_names:
            labels.append(f"{primitives.METADATA_LABEL_APP_NAME} in ({','.join(artifact_names)})")

        api_client = await self._get_api_client(environment)

        api = client.AppsV1Api(api_client)
        deployments = api.list_deployment_for_all_namespaces(label_selector=",".join(labels))

        for deployment in deployments.items:
            if not deployment.metadata or not deployment.metadata.labels or not deployment.metadata.annotations:
                continue

            artifact_reference = _get_artifact_reference_from_metadata(deployment.metadata)
            annotation = deployment.metadata.annotations.get(primitives.METADATA_ANNOTATION_ARTIFACT)
            if not artifact_reference or not annotation:
                continue

            try:
                artifact = Artifact.model_validate_json(annotation)
                if not artifact.execution or not artifact.execution.requires.services:
                    continue

                for service_requirement in artifact.execution.requires.services:
                    if service_project_names and service_requirement.project_name not in service_project_names:
                        continue

                    if service_artifact_names and service_requirement.artifact_name not in service_artifact_names:
                        continue

                    if service_names and service_requirement.service_name not in service_names:
                        continue

                    if service_types and True:
                        continue

                    services_required.append(
                        (
                            artifact_reference,
                            ProvidedServiceReference(
                                project_name=service_requirement.project_name,
                                artifact_name=service_requirement.artifact_name,
                                service_name=service_requirement.service_name,
                            ),
                        )
                    )
            except ValidationError:
                pass

        return services_required

    async def resolve_artifact_reference(
        self, environment: KubernetesAPIEnvironment, artifact_reference: ArtifactReference
    ) -> Artifact:
        labels = [
            f"{primitives.METADATA_LABEL_APP_MANAGED_BY}={primitives.METADATA_MANAGED_BY}",
            f"{primitives.METADATA_LABEL_ENVIRONMENT}={environment.name}",
            f"{primitives.METADATA_LABEL_APP_PART_OF}={artifact_reference.project_name}",
            f"{primitives.METADATA_LABEL_APP_NAME}={artifact_reference.artifact_name}",
            f"{primitives.METADATA_LABEL_APP_VERSION}={artifact_reference.version}",
        ]

        api_client = await self._get_api_client(environment)
        api = client.AppsV1Api(api_client)
        deployments = api.list_deployment_for_all_namespaces(label_selector=",".join(labels))

        for deployment in deployments.items:
            if not deployment.metadata or not deployment.metadata.annotations:
                continue

            annotation = deployment.metadata.annotations.get(primitives.METADATA_ANNOTATION_ARTIFACT)
            if not annotation:
                continue

            try:
                artifact = Artifact.model_validate_json(annotation)

                if artifact.name == artifact_reference.artifact_name:
                    return artifact

            except ValidationError:
                pass

        raise ArtifactNotFound(artifact_reference)

    async def resolve_bolt_reference(
        self, environment: KubernetesAPIEnvironment, bolt_reference: BoltReference
    ) -> Bolt:
        # Because we currently stripe a Bolt's Artifacts across multiple Deployments, we can reconstruct the Bolt from all of them.
        # It's limited to only Artifacts that can be excecuted and have been deployed.
        # Remove this when we use CRDs.

        labels = [
            f"{primitives.METADATA_LABEL_APP_MANAGED_BY}={primitives.METADATA_MANAGED_BY}",
            f"{primitives.METADATA_LABEL_ENVIRONMENT}={environment.name}",
            f"{primitives.METADATA_LABEL_APP_PART_OF}={bolt_reference.project_name}",
            f"{primitives.METADATA_LABEL_APP_VERSION}={bolt_reference.version}",
        ]

        api_client = await self._get_api_client(environment)

        api = client.AppsV1Api(api_client)
        # Assemble Artifacts
        artifacts = []
        deployments = api.list_deployment_for_all_namespaces(label_selector=",".join(labels))

        for deployment in deployments.items:
            if not deployment.metadata or not deployment.metadata.labels or not deployment.metadata.annotations:
                continue

            annotation = deployment.metadata.annotations.get(primitives.METADATA_ANNOTATION_ARTIFACT)
            if not annotation:
                continue

            try:
                artifact = Artifact.model_validate_json(annotation)
                artifacts.append(artifact)

            except ValidationError:
                pass

        # Assemble VirtualProvidedServices
        virtual_provided_services = []

        if artifacts or virtual_provided_services:
            bolt_provides = BoltProvides(services=virtual_provided_services)

            return Bolt(
                artifacts=artifacts,
                project=bolt_reference.project_name,
                provides=bolt_provides,
                version=bolt_reference.version,
            )

        raise BoltNotFound(bolt_reference)

    async def resolve_provided_resource_reference(
        self, environment: KubernetesAPIEnvironment, provided_resource_reference: ProvidedResourceReference
    ) -> ResolvedProvidedResource:
        for provided_resource in await self.list_provided_resources(
            environment,
            project_names=[provided_resource_reference.project_name],
            resource_names=[provided_resource_reference.resource_name],
        ):
            return provided_resource

        raise ProvidedResourceNotFound(provided_resource_reference)

    async def resolve_provided_service_reference(
        self,
        environment: KubernetesAPIEnvironment,
        provided_service_reference: ProvidedServiceReference,
        *,
        externalized: bool = False,
    ) -> ResolvedProvidedService:
        for provided_service in await self.list_provided_services(
            environment,
            project_names=[provided_service_reference.project_name],
            artifact_names=[provided_service_reference.artifact_name],
            service_names=[provided_service_reference.service_name],
            externalized=externalized,
        ):
            return provided_service

        raise ProvidedServiceNotFound(provided_service_reference)

    async def resolve_resource_requirement(
        self, environment: KubernetesAPIEnvironment, resource_requirement: ResourceRequirement
    ) -> ResolvedProvidedResource:
        provided_resource_reference = ProvidedResourceReference(
            project_name=resource_requirement.project_name,
            resource_name=resource_requirement.resource_name,
        )

        return await self.resolve_provided_resource_reference(environment, provided_resource_reference)

    async def resolve_service_requirement(
        self,
        environment: KubernetesAPIEnvironment,
        service_requirement: ServiceRequirement,
        *,
        externalized: bool = False,
    ) -> ResolvedProvidedService:
        provided_service_reference = ProvidedServiceReference(
            project_name=service_requirement.project_name,
            artifact_name=service_requirement.artifact_name,
            service_name=service_requirement.service_name,
        )
        return await self.resolve_provided_service_reference(environment, provided_service_reference)

    async def remove(self, environment: KubernetesAPIEnvironment, bolt: Bolt, *, wait: bool = False):
        pass

    def _ensure_namespace_exists(self, environment: KubernetesAPIEnvironment, api_client: ApiClient, namespace: str):
        """Ensure the specified Environment has a properly setup Kubernetes Namespace."""

        api = client.CoreV1Api(api_client)

        labels = generate_environment_labels(environment)

        try:
            existing_namespace = api.read_namespace(namespace)

        except ApiException:
            api.create_namespace(
                client.V1Namespace(
                    metadata=client.V1ObjectMeta(
                        annotations={
                            primitives.METADATA_ANNOTATION_ENVIRONMENT: environment.model_dump_json(
                                include={"name", "tier", "title"}
                            )
                        },
                        labels=labels,
                        name=namespace,
                    )
                )
            )

        else:
            # Update labels
            existing_metadata = existing_namespace.metadata or client.V1ObjectMeta()
            existing_metadata.labels = existing_metadata.labels or {}
            existing_metadata.labels.update(labels)
            api.patch_namespace(namespace, client.V1Namespace(metadata=existing_metadata))


def _get_artifact_reference_from_metadata(metadata: client.V1ObjectMeta) -> ArtifactReference | None:
    if labels := metadata.labels:
        project_name = labels.get(primitives.METADATA_LABEL_APP_PART_OF)
        artifact_name = labels.get(primitives.METADATA_LABEL_APP_NAME)
        version = labels.get(primitives.METADATA_LABEL_APP_VERSION)

        if project_name and artifact_name and version:
            return ArtifactReference(project_name=project_name, artifact_name=artifact_name, version=version)
