"""State handling for target-side Gateway resource operations."""

from __future__ import annotations

from typing import Any

from .client import GatewayAPIError, GatewayRemoteClient
from .resources import RESOURCE_SPECS, ResourceSpec, api_payload

API_ROOT = "/api/gateway/v1/"
READ_ONLY_FIELDS = frozenset({"id", "created", "modified", "url"})


def _resource_path(spec: ResourceSpec, resource_id: Any = None) -> str:
    path = f"{API_ROOT}{spec.endpoint}/"
    return f"{path}{resource_id}/" if resource_id is not None else path


def _find_resource(client: GatewayRemoteClient, resource: str, data: dict) -> dict | None:
    spec = RESOURCE_SPECS[resource]
    lookup = data.get("id") or data.get("name")
    if lookup is None:
        raise ValueError(f"Cannot find {resource}: provide name or id")

    if str(lookup).strip().isdigit():
        status, _, current = client.get(_resource_path(spec, int(str(lookup).strip())))
        return current if status < 400 and isinstance(current, dict) else None

    results = client.paginated(_resource_path(spec), query={"name": lookup})
    if not results:
        return None
    current = results[0]
    if spec.full_resource_lookup and current.get("id") is not None:
        status, _, full = client.get(_resource_path(spec, current["id"]))
        if status < 400 and isinstance(full, dict):
            current = full
    return current


def _resolve_fk(client: GatewayRemoteClient, endpoint: str, value: Any) -> int:
    if str(value).strip().isdigit():
        return int(str(value).strip())
    matches = client.paginated(f"{API_ROOT}{endpoint}/", query={"name": value})
    if not matches:
        raise ValueError(f"Could not find {endpoint.rstrip('s')} named '{value}'")
    return int(matches[0]["id"])


def _same_value(desired: Any, current: Any) -> bool:
    if isinstance(desired, (dict, list)) or isinstance(current, (dict, list)):
        return desired == current
    return desired == current or (desired is not None and current is not None and str(desired) == str(current))


def _needs_update(payload: dict, current: dict, enforced: bool) -> bool:
    for key, desired in payload.items():
        if key not in current:
            continue
        actual = current.get(key)
        if desired is None and not enforced:
            continue
        if not _same_value(desired, actual):
            return True
    return False


def _output_fields(resource: str, item: dict | None) -> dict:
    if not item:
        return {}
    spec = RESOURCE_SPECS[resource]
    output = {field: item[field] for field in spec.fields if field in item}
    if "id" in item:
        output["id"] = item["id"]
    if resource == "service_cluster" and output.get("service_type") is not None:
        output["service_type"] = str(output["service_type"])
    if resource == "service_node" and output.get("service_cluster") is not None:
        output["service_cluster"] = str(output["service_cluster"])
    return output


def _resource_result(resource: str, item: dict | None, changed: bool, **extra) -> dict:
    fields = _output_fields(resource, item)
    result = {
        "changed": changed,
        "failed": False,
        resource: fields,
        **fields,
    }
    result.update(extra)
    return result


def _validate_route_timeout(client: GatewayRemoteClient, data: dict) -> None:
    request_timeout = data.get("request_timeout_seconds")
    idle_timeout = data.get("idle_timeout_seconds")
    if request_timeout is None and idle_timeout is None:
        return

    try:
        status, _, settings = client.get(f"{API_ROOT}settings/all/")
        if status >= 400 or not isinstance(settings, dict):
            settings = {}
    except Exception:
        settings = {}

    request_floor = settings.get("request_timeout") or 30
    idle_floor = settings.get("idle_timeout") or 15
    errors = []
    try:
        if request_timeout is not None and int(request_timeout) < int(request_floor):
            errors.append(
                f"request_timeout_seconds ({request_timeout}) is below the global proxy request_timeout floor ({request_floor})"
            )
    except (TypeError, ValueError):
        pass
    try:
        if idle_timeout is not None and int(idle_timeout) < int(idle_floor):
            errors.append(f"idle_timeout_seconds ({idle_timeout}) is below the global proxy idle_timeout floor ({idle_floor})")
    except (TypeError, ValueError):
        pass
    if errors:
        raise ValueError("; ".join(errors))


def _settings_operation(client: GatewayRemoteClient, data: dict, check_mode: bool) -> dict:
    status, _, current = client.get(f"{API_ROOT}settings/all/")
    if status >= 400 or not isinstance(current, dict):
        raise GatewayAPIError(f"Gateway settings lookup failed with HTTP {status}", status)
    requested = data.get("settings") or {}
    if not isinstance(requested, dict):
        raise ValueError("settings must be a mapping")

    changes = {key: value for key, value in requested.items() if str(current.get(key)) != str(value)}
    inner = {
        "changed": bool(changes),
        "old_values": {key: current.get(key) for key in changes},
        "new_values": changes,
    }
    if not changes or check_mode:
        inner["settings"] = current
    elif changes:
        status, _, _ = client.request_json("PUT", f"{API_ROOT}settings/all/", payload=changes)
        if status >= 400:
            raise GatewayAPIError(f"Gateway settings update failed with HTTP {status}", status)
    return {"changed": bool(changes), "failed": False, "settings": inner}


def run_gateway_resource(params: dict, check_mode: bool) -> dict:
    """Execute one Gateway resource operation and return Ansible result data."""
    resource = params["resource"]
    data = params.get("resource_data") or {}
    client = GatewayRemoteClient(params)
    client.ensure_v1()
    if resource == "settings":
        return _settings_operation(client, data, check_mode)
    if resource not in RESOURCE_SPECS:
        raise ValueError(f"Remote target execution is not supported for Gateway resource '{resource}'")

    state = data.get("state", "present")
    if state not in {"present", "absent", "exists", "enforced"}:
        raise ValueError(f"Unknown state '{state}' for Gateway resource '{resource}'")

    current = _find_resource(client, resource, data)
    if state == "exists":
        if current is None:
            return _resource_result(resource, None, False, exists=False, msg=f"{resource} '{data.get('name', data.get('id'))}' does not exist")
        return _resource_result(resource, current, False, exists=True)

    if state == "absent":
        if current is None:
            return {"changed": False, "failed": False, resource: {"state": "absent"}, "msg": f"{resource} is already absent"}
        resource_id = current.get("id")
        if check_mode:
            return {"changed": True, "failed": False, resource: {"state": "absent", "id": resource_id}, "id": resource_id}
        status, _, _ = client.request_json("DELETE", _resource_path(RESOURCE_SPECS[resource], resource_id), allow_404=True)
        if status not in (200, 202, 204, 404):
            raise GatewayAPIError(f"Gateway {resource} delete failed with HTTP {status}", status)
        return {"changed": status != 404, "failed": False, resource: {"id": resource_id}, "id": resource_id}

    spec = RESOURCE_SPECS[resource]
    if current is None:
        operation = "create"
        payload = api_payload(resource, data, operation, set(params.get("provided_fields") or []), lambda endpoint, value: _resolve_fk(client, endpoint, value))
        if check_mode:
            lookup = data.get("name") or data.get("new_name")
            return {"changed": True, "failed": False, resource: {"name": lookup, "id": None}}
        _validate_resource_payload(resource, data, operation)
        if resource == "route":
            _validate_route_timeout(client, data)
        status, _, item = client.request_json("POST", _resource_path(spec), payload=payload)
        if status >= 400:
            raise GatewayAPIError(f"Gateway {resource} create failed with HTTP {status}", status)
        if not isinstance(item, dict) or not item.get("id"):
            item = _find_resource(client, resource, {"name": payload.get("name")})
        return _resource_result(resource, item or payload, True)

    operation = "update" if state == "present" else "enforced"
    payload = api_payload(resource, data, operation, set(params.get("provided_fields") or []), lambda endpoint, value: _resolve_fk(client, endpoint, value))

    if resource == "http_port" and payload.get("number") is None:
        payload["number"] = current.get("number")

    changed = _needs_update(payload, current, enforced=state == "enforced")
    if check_mode:
        if not changed:
            return _resource_result(resource, current, False)
        return {
            "changed": True,
            "failed": False,
            resource: {"name": data.get("name") or current.get("name"), "id": current.get("id")},
        }
    _validate_resource_payload(resource, data, operation)
    if not changed:
        return _resource_result(resource, current, False)

    if resource == "route":
        _validate_route_timeout(client, data)
    resource_id = current.get("id")
    status, _, updated = client.request_json("PATCH", _resource_path(spec, resource_id), payload=payload)
    if status >= 400:
        raise GatewayAPIError(f"Gateway {resource} update failed with HTTP {status}", status)
    if not isinstance(updated, dict) or not updated:
        status, _, updated = client.get(_resource_path(spec, resource_id))
    return _resource_result(resource, updated if status < 400 and isinstance(updated, dict) else current, True)


def _validate_resource_payload(resource: str, data: dict, operation: str) -> None:
    """Apply resource-level validations performed by the controller transforms."""
    if resource != "route":
        return
    enable_gateway_auth = data.get("enable_gateway_auth")
    enable_mtls = data.get("enable_mtls")
    if operation == "create":
        enable_gateway_auth = True if enable_gateway_auth is None else enable_gateway_auth
        enable_mtls = False if enable_mtls is None else enable_mtls
    if enable_gateway_auth and enable_mtls:
        raise ValueError("Mutual TLS can only be enabled when gateway auth is disabled")

