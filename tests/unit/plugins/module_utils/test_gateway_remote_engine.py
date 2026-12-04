"""Tests for target-side Gateway resource operations."""

from __future__ import annotations

from unittest.mock import patch

import pytest
from ansible_collections.ansible.platform.plugins.module_utils.gateway_remote import engine


class FakeClient:
    def __init__(self, params):
        self.responses = params["responses"]
        self.calls = []

    def ensure_v1(self):
        self.calls.append(("ensure_v1",))

    def get(self, path, query=None):
        self.calls.append(("GET", path, query))
        return self.responses.get(("GET", path), (200, {}, {}))

    def paginated(self, path, query=None):
        self.calls.append(("LIST", path, query))
        query_key = tuple(sorted((query or {}).items()))
        return self.responses.get(("LIST", path, query_key), [])

    def request_json(self, method, path, query=None, payload=None, allow_404=False):
        self.calls.append((method, path, query, payload))
        return self.responses.get((method, path), (201, {}, payload or {}))


def _run(params, check_mode=False):
    client = FakeClient(params)
    with patch.object(engine, "GatewayRemoteClient", return_value=client):
        result = engine.run_gateway_resource(params, check_mode)
    return result, client


def test_service_type_create_uses_gateway_v1_and_returns_flat_and_nested_data():
    params = {
        "resource": "service_type",
        "resource_data": {"name": "remote-test", "ping_url": "/status/", "state": "present"},
        "provided_fields": ["name", "ping_url"],
        "responses": {
            ("LIST", "/api/gateway/v1/service_types/", (("name", "remote-test"),)): [],
            ("POST", "/api/gateway/v1/service_types/"): (201, {}, {"id": 9, "name": "remote-test", "ping_url": "/status/"}),
        },
    }

    result, client = _run(params)

    assert result["changed"] is True
    assert result["service_type"] == {"id": 9, "name": "remote-test", "ping_url": "/status/"}
    assert result["name"] == "remote-test"
    assert ("POST", "/api/gateway/v1/service_types/", None, {"name": "remote-test", "ping_url": "/status/"}) in client.calls


def test_present_existing_service_type_is_idempotent():
    current = {"id": 4, "name": "remote-test", "ping_url": "/status/"}
    params = {
        "resource": "service_type",
        "resource_data": {"name": "remote-test", "ping_url": "/status/", "state": "present"},
        "provided_fields": ["name", "ping_url"],
        "responses": {("LIST", "/api/gateway/v1/service_types/", (("name", "remote-test"),)): [current]},
    }

    result, client = _run(params)

    assert result["changed"] is False
    assert result["service_type"]["id"] == 4
    assert not any(call[0] in {"POST", "PATCH"} for call in client.calls)


def test_settings_check_mode_reports_only_requested_key_changes():
    params = {
        "resource": "settings",
        "resource_data": {"settings": {"request_timeout": 60}},
        "responses": {("GET", "/api/gateway/v1/settings/all/"): (200, {}, {"request_timeout": 30, "idle_timeout": 15})},
    }

    result, client = _run(params, check_mode=True)

    assert result["changed"] is True
    assert result["settings"] == {
        "changed": True,
        "old_values": {"request_timeout": 30},
        "new_values": {"request_timeout": 60},
        "settings": {"request_timeout": 30, "idle_timeout": 15},
    }
    assert not any(call[0] == "PUT" for call in client.calls)


def test_service_node_cluster_name_resolves_to_current_foreign_key_id():
    params = {
        "resource": "service_node",
        "resource_data": {"name": "node-a", "service_cluster": "cluster-a", "state": "present"},
        "provided_fields": ["name", "service_cluster"],
        "responses": {
            ("LIST", "/api/gateway/v1/service_nodes/", (("name", "node-a"),)): [
                {"id": 3, "name": "node-a", "service_cluster": 7}
            ],
            ("LIST", "/api/gateway/v1/service_clusters/", (("name", "cluster-a"),)): [{"id": 7, "name": "cluster-a"}],
        },
    }

    result, client = _run(params)

    assert result["changed"] is False
    assert result["service_node"]["service_cluster"] == "7"
    assert ("LIST", "/api/gateway/v1/service_clusters/", {"name": "cluster-a"}) in client.calls


def test_route_timeout_floor_is_checked_before_update():
    params = {
        "resource": "route",
        "resource_data": {"name": "route-a", "request_timeout_seconds": 20, "state": "present"},
        "provided_fields": ["name", "request_timeout_seconds"],
        "responses": {
            ("LIST", "/api/gateway/v1/routes/", (("name", "route-a"),)): [
                {"id": 2, "name": "route-a", "request_timeout_seconds": 40}
            ],
            ("GET", "/api/gateway/v1/routes/2/"): (200, {}, {"id": 2, "name": "route-a", "request_timeout_seconds": 40}),
            ("GET", "/api/gateway/v1/settings/all/"): (200, {}, {"request_timeout": 30}),
        },
    }

    with pytest.raises(ValueError, match="below the global proxy request_timeout floor"):
        _run(params)


def test_absent_resource_deletes_by_resolved_id():
    params = {
        "resource": "service_type",
        "resource_data": {"name": "remote-test", "state": "absent"},
        "responses": {
            ("LIST", "/api/gateway/v1/service_types/", (("name", "remote-test"),)): [{"id": 9, "name": "remote-test"}],
            ("DELETE", "/api/gateway/v1/service_types/9/"): (204, {}, {}),
        },
    }

    result, client = _run(params)

    assert result["changed"] is True
    assert result["service_type"] == {"id": 9}
    assert ("DELETE", "/api/gateway/v1/service_types/9/", None, None) in client.calls


def test_enforced_service_type_clears_omitted_optional_paths_as_empty_strings():
    current = {"id": 4, "name": "remote-test", "ping_url": "/status/", "login_path": "/login/"}
    expected_payload = {"name": "remote-test", "ping_url": "", "login_path": "", "logout_path": "", "service_index_path": ""}
    params = {
        "resource": "service_type",
        "resource_data": {"name": "remote-test", "state": "enforced"},
        "responses": {
            ("LIST", "/api/gateway/v1/service_types/", (("name", "remote-test"),)): [current],
            ("PATCH", "/api/gateway/v1/service_types/4/"): (200, {}, {**current, **expected_payload}),
        },
    }

    result, client = _run(params)

    assert result["changed"] is True
    assert ("PATCH", "/api/gateway/v1/service_types/4/", None, expected_payload) in client.calls


def test_enforced_http_port_does_not_send_nulls_for_omitted_fields():
    current = {"id": 7, "name": "https", "number": 443, "use_https": True, "is_api_port": True}
    expected_payload = {"name": "https", "number": 8443}
    params = {
        "resource": "http_port",
        "resource_data": {"name": "https", "number": 8443, "state": "enforced"},
        "responses": {
            ("LIST", "/api/gateway/v1/http_ports/", (("name", "https"),)): [current],
            ("PATCH", "/api/gateway/v1/http_ports/7/"): (200, {}, {**current, **expected_payload}),
        },
    }

    result, client = _run(params)

    assert result["changed"] is True
    assert ("PATCH", "/api/gateway/v1/http_ports/7/", None, expected_payload) in client.calls


def test_route_create_rejects_mutual_tls_with_gateway_auth():
    params = {
        "resource": "route",
        "resource_data": {
            "name": "route-a",
            "enable_gateway_auth": True,
            "enable_mtls": True,
            "state": "present",
        },
        "provided_fields": ["name", "enable_gateway_auth", "enable_mtls"],
        "responses": {("LIST", "/api/gateway/v1/routes/", (("name", "route-a"),)): []},
    }

    with pytest.raises(ValueError, match="Mutual TLS can only be enabled"):
        _run(params)
