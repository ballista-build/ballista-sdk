import base64
from abc import ABCMeta, abstractmethod
from dataclasses import dataclass, field
from typing import Literal, Self, cast, override

from kubernetes import client
from kubernetes.client.exceptions import ApiException

from ballista_sdk.adapters import SettingsAdapter
from ballista_sdk.adapters.primitives import ArtifactReference, BoundSetting, ProvidedResourceReference
from ballista_sdk.adapters.settings import SettingsOperation
from ballista_sdk.api.v1 import (
    Environment,
    Setting,
    SettingDataType,
    SettingValue,
)

from .environments import (
    KubernetesAPIEnvironment,
    KubernetesEnvironmentConfig,
    get_environment_apiclient,
    get_environment_config,
)
from .generation import generate_artifact_settings_refname, generate_resource_settings_refname


@dataclass
class BaseKubernetesAPISettingsAdapter[SettingKind](
    SettingsAdapter[KubernetesAPIEnvironment], SettingsOperation[KubernetesAPIEnvironment], metaclass=ABCMeta
):
    """SettingsAdapter using the Kubernetes API."""

    _loaded: dict[tuple[KubernetesAPIEnvironment, str, str], SettingKind] = field(default_factory=dict, init=False)
    """Loaded objects."""
    _pending_writes: dict[tuple[KubernetesAPIEnvironment, str, str], SettingKind] = field(
        default_factory=dict, init=False
    )
    """Objects pending being written."""
    _pending_deletes: set[tuple[KubernetesAPIEnvironment, str, str]] = field(default_factory=set, init=False)
    """Objects pending being deleted."""

    def __enter__(self) -> Self:
        return self

    def __exit__(self, exc_type, exc_value, traceback) -> bool | None:
        for pending, obj in self._pending_writes.items():
            self._write_object(*pending, obj)

        self._pending_writes.clear()

        for pending in self._pending_deletes:
            self._delete_object(*pending)

        self._pending_deletes.clear()

    def _get_bound_setting_metadata(
        self,
        environment: KubernetesAPIEnvironment,
        environment_config: KubernetesEnvironmentConfig,
        bound_setting: BoundSetting,
    ) -> client.V1ObjectMeta:
        if bound_setting.artifact:
            namespace = _get_reference_kubernetes_namespace(environment, environment_config, bound_setting.artifact)
            name = generate_artifact_settings_refname(bound_setting.artifact)

        elif bound_setting.provided_resource:
            namespace = _get_reference_kubernetes_namespace(
                environment, environment_config, bound_setting.provided_resource
            )
            name = generate_resource_settings_refname(bound_setting.provided_resource)

        else:
            raise ValueError()

        return client.V1ObjectMeta(labels={}, name=name, namespace=namespace)

    def _get_bound_setting_names(
        self,
        environment: KubernetesAPIEnvironment,
        environment_config: KubernetesEnvironmentConfig,
        bound_setting: BoundSetting,
    ) -> tuple[str, str]:
        if bound_setting.artifact:
            return _get_reference_kubernetes_namespace(
                environment, environment_config, bound_setting.artifact
            ), generate_artifact_settings_refname(bound_setting.artifact)
        elif bound_setting.provided_resource:
            return _get_reference_kubernetes_namespace(
                environment, environment_config, bound_setting.provided_resource
            ), generate_resource_settings_refname(bound_setting.provided_resource)
        else:
            raise ValueError()

    def _delete_object(self, environment: KubernetesAPIEnvironment, namespace: str, ref_name: str):
        cache_key = (environment, namespace, ref_name)

        self._loaded.pop(cache_key, None)

    def delete(self, environment: KubernetesAPIEnvironment, bound_setting: BoundSetting):
        """Delete the value stored for the BoundSetting in specified Environment."""

        environment_config = get_environment_config(environment)
        namespace, ref_name = self._get_bound_setting_names(environment, environment_config, bound_setting)

        # Attempt to read a new copy of the object or use one that has pending writes.
        obj = self._pending_writes.get((environment, namespace, ref_name)) or self._read_object(
            environment, namespace, ref_name
        )

        if obj is None:
            raise ValueError()

        self._delete_object_value(obj, bound_setting)
        self._pending_writes[(environment, namespace, ref_name)] = obj

    def exists(self, environment: KubernetesAPIEnvironment, bound_setting: BoundSetting) -> bool:
        """Checks if the value for the BoundSetting exists/persists."""

        environment_config = get_environment_config(environment)
        namespace, ref_name = self._get_bound_setting_names(environment, environment_config, bound_setting)
        obj = self._read_cached_object(environment, namespace, ref_name)
        if not obj:
            return False

        try:
            self._get_object_value(obj, bound_setting)
            return True
        except Exception:
            return False

    def _read_object(self, environment: KubernetesAPIEnvironment, namespace: str, ref_name: str) -> SettingKind | None:
        return None

    def _read_cached_object(
        self, environment: KubernetesAPIEnvironment, namespace: str, ref_name: str
    ) -> SettingKind | None:
        cache_key = (environment, namespace, ref_name)

        if loaded_object := self._loaded.get(cache_key):
            return loaded_object

        return self._read_object(environment, namespace, ref_name)

    def read(self, environment: KubernetesAPIEnvironment, bound_setting: BoundSetting) -> SettingValue:
        """Retrieve the value for the BoundSetting in the specified Environment."""

        environment_config = get_environment_config(environment)
        namespace, ref_name = self._get_bound_setting_names(environment, environment_config, bound_setting)
        obj = self._read_cached_object(environment, namespace, ref_name)

        if obj is None:
            raise ValueError()

        return self._get_object_value(obj, bound_setting)

    @abstractmethod
    def _create_object(
        self,
        environment: KubernetesAPIEnvironment,
        environment_config: KubernetesEnvironmentConfig,
        bound_setting: BoundSetting,
    ) -> SettingKind: ...

    @abstractmethod
    def _get_object_value(self, obj: SettingKind, bound_setting: BoundSetting) -> SettingValue: ...

    @abstractmethod
    def _set_object_value(self, obj: SettingKind, bound_setting: BoundSetting, value: SettingValue): ...

    @abstractmethod
    def _delete_object_value(self, obj: SettingKind, bound_setting: BoundSetting): ...

    def _write_object(self, environment: KubernetesAPIEnvironment, namespace: str, ref_name: str, obj: SettingKind):
        cache_key = (environment, namespace, ref_name)

        self._loaded.pop(cache_key, None)

    def write(
        self,
        environment: KubernetesAPIEnvironment,
        bound_setting: BoundSetting,
        value: SettingValue,
    ):
        environment_config = get_environment_config(environment)
        namespace, ref_name = self._get_bound_setting_names(environment, environment_config, bound_setting)

        # Attempt to read a new copy of the object or use one that has pending writes.
        obj = (
            self._pending_writes.get((environment, namespace, ref_name))
            or self._read_object(environment, namespace, ref_name)
            or self._create_object(environment, environment_config, bound_setting)
        )

        self._set_object_value(obj, bound_setting, value)
        self._pending_writes[(environment, namespace, ref_name)] = obj


@dataclass
class KubernetesAPIConfigsAdapter(BaseKubernetesAPISettingsAdapter[client.V1ConfigMap]):
    """Configs adapter using the Kubernetes API."""

    @property
    def verify_before_deploy(self) -> Literal[True]:
        return True

    def _create_object(
        self,
        environment: KubernetesAPIEnvironment,
        environment_config: KubernetesEnvironmentConfig,
        bound_setting: BoundSetting,
    ) -> client.V1ConfigMap:
        return client.V1ConfigMap(
            api_version="v1",
            kind="ConfigMap",
            metadata=self._get_bound_setting_metadata(environment, environment_config, bound_setting),
        )

    @override
    def _read_object(
        self, environment: KubernetesAPIEnvironment, namespace: str, ref_name: str
    ) -> client.V1ConfigMap | None:
        api_client = get_environment_apiclient(environment)
        api = client.CoreV1Api(api_client)
        try:
            return api.read_namespaced_config_map(name=ref_name, namespace=namespace)
        except ApiException:
            return None

    @override
    def _write_object(
        self, environment: KubernetesAPIEnvironment, namespace: str, ref_name: str, obj: client.V1ConfigMap
    ):
        api_client = get_environment_apiclient(environment)

        api = client.CoreV1Api(api_client)
        try:
            api.read_namespaced_config_map(name=ref_name, namespace=namespace)
        except ApiException:
            api.create_namespaced_config_map(namespace=namespace, body=obj)
        else:
            api.replace_namespaced_config_map(name=ref_name, namespace=namespace, body=obj)

        self._loaded.pop((environment, namespace, ref_name), None)

    def _get_object_value(self, obj: client.V1ConfigMap, bound_setting: BoundSetting) -> SettingValue:
        source = obj.binary_data if bound_setting.setting.type == SettingDataType.BYTES else obj.data

        if source and (value := source.get(bound_setting.setting.name)):
            match bound_setting.setting.type:
                case SettingDataType.BOOL:
                    return value.lower() == "true"
                case SettingDataType.BYTES:
                    return base64.b64decode(value)
                case SettingDataType.DOUBLE | SettingDataType.FLOAT:
                    return float(value)
                case SettingDataType.INT32 | SettingDataType.INT64 | SettingDataType.UINT32 | SettingDataType.UINT64:
                    return int(value)
                case SettingDataType.STRING:
                    return value

        raise ValueError()

    def _set_object_value(self, obj: client.V1ConfigMap, bound_setting: BoundSetting, value: SettingValue):
        setting_key = bound_setting.alias or bound_setting.setting.name

        if bound_setting.setting.type == SettingDataType.BYTES:
            # Bytes go into binary_data as a base64 encoded string.
            encoded_value = base64.b64encode(cast(bytes, value)).decode()

            obj.binary_data = obj.binary_data or {}
            obj.binary_data[setting_key] = encoded_value

        else:
            encoded_value = str(value)

            obj.data = obj.data or {}
            obj.data[setting_key] = encoded_value

    def _delete_object_value(self, obj: client.V1ConfigMap, bound_setting: BoundSetting):
        setting_key = bound_setting.alias or bound_setting.setting.name

        if bound_setting.setting.type == SettingDataType.BYTES:
            if obj.binary_data and setting_key in obj.binary_data:
                obj.binary_data.pop(setting_key)
                return

        else:
            if obj.data and setting_key in obj.data:
                obj.data.pop(setting_key)
                return

        raise ValueError()


@dataclass
class KubernetesAPISecretsAdapter(BaseKubernetesAPISettingsAdapter[client.V1Secret]):
    @property
    def verify_before_deploy(self) -> Literal[True]:
        return True

    def _create_object(
        self,
        environment: KubernetesAPIEnvironment,
        environment_config: KubernetesEnvironmentConfig,
        bound_setting: BoundSetting,
    ) -> client.V1Secret:
        return client.V1Secret(
            api_version="v1",
            kind="Secret",
            metadata=self._get_bound_setting_metadata(environment, environment_config, bound_setting),
            type="Opaque",
        )

    @override
    def _read_object(
        self, environment: KubernetesAPIEnvironment, namespace: str, ref_name: str
    ) -> client.V1Secret | None:
        api_client = get_environment_apiclient(environment)

        api = client.CoreV1Api(api_client)
        try:
            return api.read_namespaced_secret(name=ref_name, namespace=namespace)
        except ApiException:
            return None

    @override
    def _write_object(self, environment: KubernetesAPIEnvironment, namespace: str, ref_name: str, obj: client.V1Secret):
        api_client = get_environment_apiclient(environment)

        api = client.CoreV1Api(api_client)
        try:
            api.read_namespaced_secret(name=ref_name, namespace=namespace)
        except ApiException:
            api.create_namespaced_secret(namespace=namespace, body=obj)
        else:
            api.replace_namespaced_secret(name=ref_name, namespace=namespace, body=obj)

        self._loaded.pop((environment, namespace, ref_name), None)

    def _get_object_value(self, obj: client.V1Secret, bound_setting: BoundSetting) -> SettingValue:
        setting_key = bound_setting.alias or bound_setting.setting.name

        if obj.data and (value := obj.data.get(setting_key)):
            bytes_value = base64.b64decode(value)

            if bound_setting.setting.type == SettingDataType.BYTES:
                return bytes_value

            decoded_string = bytes_value.decode()
            match bound_setting.setting.type:
                case SettingDataType.BOOL:
                    return decoded_string.lower() == "true"
                case SettingDataType.DOUBLE | SettingDataType.FLOAT:
                    return float(decoded_string)
                case SettingDataType.INT32 | SettingDataType.INT64 | SettingDataType.UINT32 | SettingDataType.UINT64:
                    return int(decoded_string)
                case _:
                    return decoded_string

        raise ValueError()

    def _set_object_value(self, obj: client.V1Secret, bound_setting: BoundSetting, value: SettingValue):
        bytes_value = cast(bytes, value) if bound_setting.setting.type == SettingDataType.BYTES else str(value).encode()

        setting_key = bound_setting.alias or bound_setting.setting.name
        obj.data = obj.data or {}
        obj.data[setting_key] = base64.b64encode(bytes_value).decode()

    def _delete_object_value(self, obj: client.V1Secret, bound_setting: BoundSetting):
        setting_key = bound_setting.alias or bound_setting.setting.name
        if obj.data and setting_key in obj.data:
            del obj.data[setting_key]

        else:
            raise ValueError()


def _get_reference_kubernetes_namespace(
    environment: Environment,
    environment_config: KubernetesEnvironmentConfig,
    reference: ArtifactReference | ProvidedResourceReference,
) -> str:
    if environment_config.project_namespaces:
        return f"{reference.project_name}-{environment.name}"
    else:
        return environment.name
