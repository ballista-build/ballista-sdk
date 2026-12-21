from dataclasses import dataclass, field

import pytest
from kubernetes import client as kubernetes_client

from ballista_sdk.adapters.docker_compose.settings import DockerComposeSettingsAdapter
from ballista_sdk.adapters.infrastructure import InfrastructureAdapter
from ballista_sdk.adapters.kubernetes.environments import KubernetesAPIEnvironment
from ballista_sdk.adapters.kubernetes.settings import (
    KubernetesAPIConfigsAdapter,
    KubernetesAPISecretsAdapter,
)
from ballista_sdk.adapters.primitives import (
    ArtifactReference,
    BoundArtifactSetting,
    BoundResourceSetting,
    BoundSetting,
    ProvidedResourceReference,
)
from ballista_sdk.adapters.settings import SettingsAdapter
from ballista_sdk.api.v1 import (
    ConfigRequirement,
    Environment,
    ProvidedResource,
    ProvidedResourceConfig,
    ProvidedResourceSecret,
    ResourceInstance,
    ResourceRequirementInstance,
    SecretRequirement,
    SettingDataType,
    SettingValue,
)


@dataclass
class MockKubernetesConfigsAdapter(KubernetesAPIConfigsAdapter):
    _persisted: dict[tuple[KubernetesAPIEnvironment, str, str], kubernetes_client.V1ConfigMap] = field(
        default_factory=dict
    )

    def _read_object(
        self, environment: KubernetesAPIEnvironment, namespace: str, ref_name: str
    ) -> kubernetes_client.V1ConfigMap | None:
        if obj := self._persisted.get((environment, namespace, ref_name)):
            return obj

    def _write_object(
        self, environment: KubernetesAPIEnvironment, namespace: str, ref_name: str, obj: kubernetes_client.V1ConfigMap
    ):
        cache_key = (environment, namespace, ref_name)

        self._persisted[cache_key] = obj
        self._loaded.pop(cache_key, None)


@dataclass
class MockKubernetesSecretsAdapter(KubernetesAPISecretsAdapter):
    _persisted: dict[tuple[KubernetesAPIEnvironment, str, str], kubernetes_client.V1Secret] = field(
        default_factory=dict
    )

    def _read_object(
        self, environment: KubernetesAPIEnvironment, namespace: str, ref_name: str
    ) -> kubernetes_client.V1Secret | None:
        if obj := self._persisted.get((environment, namespace, ref_name)):
            return obj

    def _write_object(
        self, environment: KubernetesAPIEnvironment, namespace: str, ref_name: str, obj: kubernetes_client.V1Secret
    ):
        cache_key = (environment, namespace, ref_name)

        self._persisted[cache_key] = obj
        self._loaded.pop(cache_key, None)


@pytest.fixture(
    params=[
        pytest.param("docker-compose", marks=[pytest.mark.unit]),
        pytest.param("mock-kubernetes-config-map", marks=[pytest.mark.unit]),
        pytest.param("kubernetes-config-map", marks=[pytest.mark.integration]),
    ]
)
def environment_with_configs_adapters(
    request,
    environment_with_docker_compose_adapter: tuple[Environment, InfrastructureAdapter],
    environment_with_kubernetes_api_adapter: tuple[Environment, InfrastructureAdapter],
) -> tuple[Environment, SettingsAdapter]:
    match request.param:
        case "docker-compose":
            return environment_with_docker_compose_adapter[0], DockerComposeSettingsAdapter()
        case "mock-kubernetes-config-map":
            return environment_with_kubernetes_api_adapter[0], MockKubernetesConfigsAdapter()
        case "kubernetes-config-map":
            return environment_with_kubernetes_api_adapter[0], KubernetesAPIConfigsAdapter()

    raise ValueError()


@pytest.fixture(
    params=[
        pytest.param("docker-compose", marks=[pytest.mark.unit]),
        pytest.param("mock-kubernetes-secret", marks=[pytest.mark.unit]),
        pytest.param("kubernetes-secret", marks=[pytest.mark.integration]),
    ]
)
def environment_with_secrets_adapters(
    request,
    environment_with_docker_compose_adapter: tuple[Environment, InfrastructureAdapter],
    environment_with_kubernetes_api_adapter: tuple[Environment, InfrastructureAdapter],
) -> tuple[Environment, SettingsAdapter]:
    match request.param:
        case "docker-compose":
            return environment_with_docker_compose_adapter[0], DockerComposeSettingsAdapter()
        case "mock-kubernetes-secret":
            return environment_with_kubernetes_api_adapter[0], MockKubernetesSecretsAdapter()
        case "kubernetes-secret":
            return environment_with_kubernetes_api_adapter[0], KubernetesAPISecretsAdapter()

    raise ValueError()


@pytest.fixture(scope="session")
def sample_settings() -> list[tuple[str, SettingDataType, SettingValue]]:
    return [
        ("bool-false", SettingDataType.BOOL, False),
        ("bool-true", SettingDataType.BOOL, True),
        ("bytes", SettingDataType.BYTES, bytes.fromhex("2EF0F1F2")),
        ("float", SettingDataType.FLOAT, 1.24),
        ("int32-pos", SettingDataType.INT32, 36),
        ("int32-neg", SettingDataType.INT32, -24593),
        ("int64-pos", SettingDataType.INT32, 12345678901),
        ("int64-neg", SettingDataType.INT32, -5678901234),
        ("string", SettingDataType.STRING, "burgundy blue hair"),
        ("uint32", SettingDataType.UINT32, 45503),
        ("uint64", SettingDataType.UINT64, 1),
    ]


@pytest.mark.unit
def test_bound_setting_names():
    artifact_ref = ArtifactReference("ephemeral", "agasi", "1.2.3")
    provided_resource_ref = ProvidedResourceReference("project", "resource")

    requirement = ConfigRequirement(name="known", type=SettingDataType.STRING)
    artifact_setting = BoundArtifactSetting(artifact_ref, requirement)
    assert artifact_setting.names == ("known",)

    artifact_setting = BoundArtifactSetting(artifact_ref, requirement, "aliased")
    assert artifact_setting.names == ("aliased",)

    artifact_setting = BoundResourceSetting(
        artifact_ref, provided_resource_ref, requirement, ResourceRequirementInstance()
    )
    assert artifact_setting.names == ("project", "resource", "known")

    artifact_setting = BoundResourceSetting(
        artifact_ref, provided_resource_ref, requirement, ResourceRequirementInstance(), "aliased"
    )
    assert artifact_setting.names == ("aliased",)

    class ExtraResourceRequirementInstance(ResourceRequirementInstance):
        req_name: str
        opt_value: int | None = None

    artifact_setting = BoundResourceSetting(
        artifact_ref, provided_resource_ref, requirement, ExtraResourceRequirementInstance(req_name="frank")
    )
    assert artifact_setting.names == ("project", "resource", "frank", "null", "known")

    artifact_setting = BoundResourceSetting(
        artifact_ref, provided_resource_ref, requirement, ExtraResourceRequirementInstance(req_name="frank"), "aliased"
    )
    assert artifact_setting.names == ("aliased",)


def _test_setting(
    settings_adapter: SettingsAdapter,
    environment: Environment,
    bound_setting: BoundSetting,
    setting_value: SettingValue,
    known_setting: BoundSetting,
):
    # Setting doesn't exist prior.
    with settings_adapter as sa:
        exists = sa.exists(environment, bound_setting)
        assert exists is False
        with pytest.raises(Exception):
            sa.read(environment, bound_setting)

        known_exists = sa.exists(environment, known_setting)
        assert known_exists is True
        known_value = sa.read(environment, known_setting)
        assert known_value == "commodity"

        sa.write(environment, bound_setting, setting_value)

    # Setting now exists.
    with settings_adapter as sa:
        exists = sa.exists(environment, bound_setting)
        assert exists is True
        value = sa.read(environment, bound_setting)
        assert value == setting_value

        known_exists = sa.exists(environment, known_setting)
        assert known_exists is True
        known_value = sa.read(environment, known_setting)
        assert known_value == "commodity"

        sa.delete(environment, bound_setting)

    # Setting no longer exists.
    with settings_adapter as sa:
        exists = sa.exists(environment, bound_setting)
        assert exists is False
        with pytest.raises(Exception):
            sa.read(environment, bound_setting)

        known_exists = sa.exists(environment, known_setting)
        assert known_exists is True
        known_value = sa.read(environment, known_setting)
        assert known_value == "commodity"


def test_configs(
    sample_settings: list[tuple[str, SettingDataType, SettingValue]],
    environment_with_secrets_adapters: tuple[Environment, SettingsAdapter],
    subtests: pytest.Subtests,
):
    environment, configs_adapters = environment_with_secrets_adapters
    artifact_ref = ArtifactReference("ephemeral", "agasi", "1.2.3")
    provided_resource_ref = ProvidedResourceReference("resource", "RESOURCE")
    resource = ResourceInstance()

    for name, type, value in sample_settings:
        artifact_config = BoundArtifactSetting(
            artifact_ref,
            ConfigRequirement(name=name, description=f"{name} description", title=f"{name} Title", type=type),
        )
        known_artifact_config = BoundArtifactSetting(
            artifact_ref, ConfigRequirement(name="known", type=SettingDataType.STRING), "aliased"
        )

        with subtests.test(type="artifact", name=name):
            with configs_adapters as ca:
                ca.write(environment, known_artifact_config, "commodity")
            _test_setting(configs_adapters, environment, artifact_config, value, known_artifact_config)

        resource_config = BoundResourceSetting(
            artifact_ref,
            provided_resource_ref,
            ProvidedResourceConfig(name=name, description=f"{name} description", title=f"{name} Title", type=type),
            resource,
        )
        known_resource_config = BoundResourceSetting(
            artifact_ref,
            provided_resource_ref,
            ProvidedResourceConfig(name="known", type=SettingDataType.STRING),
            resource,
        )
        with subtests.test(type="resource", name=name):
            with configs_adapters as ca:
                ca.write(environment, known_resource_config, "commodity")
            _test_setting(configs_adapters, environment, resource_config, value, known_resource_config)


def test_secrets(
    sample_settings: list[tuple[str, SettingDataType, SettingValue]],
    environment_with_secrets_adapters: tuple[Environment, SettingsAdapter],
    subtests: pytest.Subtests,
):
    environment, secrets_adapters = environment_with_secrets_adapters
    artifact_ref = ArtifactReference("ephemeral", "agasi", "1.2.3")
    provided_resource_ref = ProvidedResourceReference("project", "resource")
    resource = ResourceInstance()

    for name, type, value in sample_settings:
        artifact_secret = BoundArtifactSetting(
            artifact_ref,
            SecretRequirement(name=name, description=f"{name} description", title=f"{name} Title", type=type),
        )
        known_artifact_secret = BoundArtifactSetting(
            artifact_ref, SecretRequirement(name="known", type=SettingDataType.STRING), "aliased"
        )

        with subtests.test(type="artifact", name=name):
            with secrets_adapters as sa:
                sa.write(environment, known_artifact_secret, "commodity")
            _test_setting(secrets_adapters, environment, artifact_secret, value, known_artifact_secret)

        resource_secret = BoundResourceSetting(
            artifact_ref,
            provided_resource_ref,
            ProvidedResourceSecret(name=name, description=f"{name} description", title=f"{name} Title", type=type),
            resource,
        )
        known_resource_secret = BoundResourceSetting(
            artifact_ref,
            provided_resource_ref,
            ProvidedResourceSecret(name="known", type=SettingDataType.STRING),
            resource,
        )
        with subtests.test(type="resource", name=name):
            with secrets_adapters as sa:
                sa.write(environment, known_resource_secret, "commodity")
            _test_setting(secrets_adapters, environment, resource_secret, value, known_resource_secret)
