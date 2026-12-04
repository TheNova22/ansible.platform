"""Gateway v1 resource contracts supported by the remote execution helper."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class ResourceSpec:
    """Describe the Gateway API endpoint and the resource-specific mappings."""

    endpoint: str
    fields: tuple[str, ...]
    foreign_keys: dict[str, str] = field(default_factory=dict)
    create_defaults: dict[str, Any] = field(default_factory=dict)
    omit_defaults_on_update: frozenset[str] = frozenset()
    full_resource_lookup: bool = False


RESOURCE_SPECS: dict[str, ResourceSpec] = {
    "http_port": ResourceSpec(
        endpoint="http_ports",
        fields=("name", "number", "use_https", "is_api_port"),
        create_defaults={"use_https": False, "is_api_port": False},
        omit_defaults_on_update=frozenset({"use_https", "is_api_port"}),
    ),
    "service_type": ResourceSpec(
        endpoint="service_types",
        fields=("name", "ping_url", "login_path", "logout_path", "service_index_path"),
    ),
    "service_cluster": ResourceSpec(
        endpoint="service_clusters",
        fields=(
            "name",
            "service_type",
            "auth_type",
            "upstream_hostname",
            "dns_discovery_type",
            "dns_lookup_family",
            "outlier_detection_enabled",
            "outlier_detection_consecutive_5xx",
            "outlier_detection_interval_seconds",
            "outlier_detection_base_ejection_time_seconds",
            "outlier_detection_max_ejection_percent",
            "outlier_detection_split_external_local_origin_errors",
            "outlier_detection_consecutive_local_origin_failure",
            "health_checks_enabled",
            "health_check_timeout_seconds",
            "health_check_interval_seconds",
            "health_check_unhealthy_threshold",
            "health_check_healthy_threshold",
            "healthy_panic_threshold",
        ),
        foreign_keys={"service_type": "service_types"},
    ),
    "service_node": ResourceSpec(
        endpoint="service_nodes",
        fields=("name", "address", "service_cluster", "tags"),
        foreign_keys={"service_cluster": "service_clusters"},
    ),
    "service": ResourceSpec(
        endpoint="services",
        fields=(
            "name",
            "description",
            "api_slug",
            "gateway_path",
            "http_port",
            "service_cluster",
            "is_service_https",
            "is_internal_route",
            "reject_failed_basic_auth",
            "enable_gateway_auth",
            "enable_mtls",
            "service_path",
            "service_port",
            "node_tags",
            "order",
            "idle_timeout_seconds",
            "request_timeout_seconds",
        ),
        foreign_keys={"http_port": "http_ports", "service_cluster": "service_clusters"},
        create_defaults={"is_service_https": False, "enable_gateway_auth": True, "enable_mtls": False},
        omit_defaults_on_update=frozenset({"is_service_https", "enable_gateway_auth", "enable_mtls"}),
        full_resource_lookup=True,
    ),
    "route": ResourceSpec(
        endpoint="routes",
        fields=(
            "name",
            "description",
            "gateway_path",
            "http_port",
            "service_cluster",
            "is_service_https",
            "enable_gateway_auth",
            "enable_mtls",
            "is_internal_route",
            "reject_failed_basic_auth",
            "service_path",
            "service_port",
            "node_tags",
            "idle_timeout_seconds",
            "request_timeout_seconds",
        ),
        foreign_keys={"http_port": "http_ports", "service_cluster": "service_clusters"},
        create_defaults={"is_service_https": False, "enable_gateway_auth": True, "enable_mtls": False},
        omit_defaults_on_update=frozenset({"is_service_https", "enable_gateway_auth", "enable_mtls"}),
        full_resource_lookup=True,
    ),
}


def api_payload(resource: str, data: dict, operation: str, provided_fields: set[str], resolve_fk) -> dict:
    """Translate validated module arguments to the Gateway v1 request body."""
    spec = RESOURCE_SPECS[resource]
    payload: dict[str, Any] = {}

    if operation == "create":
        payload.update(spec.create_defaults)

    name = data.get("name")
    new_name = data.get("new_name")
    if operation == "create":
        if name is not None or new_name is not None:
            payload["name"] = name or new_name
    elif operation in {"update", "enforced"}:
        if new_name is not None:
            payload["name"] = new_name
        elif name is not None and not str(name).strip().isdigit():
            payload["name"] = name

    for field_name in spec.fields:
        if field_name == "name":
            continue
        if resource == "service" and field_name == "gateway_path":
            # The existing service transform derives gateway_path from api_slug
            # on create and leaves it to Gateway on updates.
            continue
        value = data.get(field_name)
        if operation == "enforced" and resource == "service_type" and field_name in {
            "ping_url",
            "login_path",
            "logout_path",
            "service_index_path",
        } and value is None:
            # The existing Gateway transform uses empty strings to clear these
            # optional paths when state=enforced.
            payload[field_name] = ""
            continue
        if field_name == "api_slug" and value is not None and operation == "create":
            payload[field_name] = value
            payload["gateway_path"] = "/" if value == "gateway" else f"/api/{value}/"
            continue
        if field_name in spec.foreign_keys and value is not None:
            payload[field_name] = resolve_fk(spec.foreign_keys[field_name], value)
            continue
        if operation == "update" and field_name in spec.omit_defaults_on_update and field_name not in provided_fields:
            continue
        if value is not None:
            payload[field_name] = value

    return payload

