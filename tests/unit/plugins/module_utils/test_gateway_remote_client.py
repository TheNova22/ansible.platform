"""Tests for safe request handling in the target-side Gateway client."""

from __future__ import annotations

from io import BytesIO
from types import SimpleNamespace
from unittest.mock import Mock, patch
from urllib.error import HTTPError

import pytest
from ansible_collections.ansible.platform.plugins.module_utils.gateway_remote.client import GatewayAPIError, GatewayRemoteClient


def test_http_error_does_not_echo_sensitive_response_body():
    secret = "private-setting-value"
    error = HTTPError("https://gateway.example/api/gateway/v1/settings/all/", 400, "Bad Request", {}, BytesIO(secret.encode()))
    client = GatewayRemoteClient(
        {
            "gateway_hostname": "https://gateway.example",
            "gateway_username": "admin",
            "gateway_password": "secret",
            "aap_max_retries": 0,
        }
    )
    client.request.open = Mock(side_effect=error)

    with pytest.raises(GatewayAPIError) as exc_info:
        client.request_json("PUT", "/api/gateway/v1/settings/all/", payload={"secret": secret})

    assert "HTTP 400" in str(exc_info.value)
    assert secret not in str(exc_info.value)


def test_http_not_found_is_returned_when_allowed():
    error = HTTPError("https://gateway.example/api/gateway/v1/routes/5/", 404, "Not Found", {}, BytesIO(b""))
    client = GatewayRemoteClient(
        {
            "gateway_hostname": "https://gateway.example",
            "gateway_token": "token-value",
            "aap_max_retries": 0,
        }
    )
    client.request.open = Mock(side_effect=error)

    status, headers, body = client.request_json("GET", "/api/gateway/v1/routes/5/", allow_404=True)

    assert status == 404
    assert headers == {}
    assert body == {}


def test_retryable_http_error_uses_configured_retry_count():
    error = HTTPError("https://gateway.example/api/gateway/v1/settings/all/", 503, "Unavailable", {}, BytesIO(b""))
    response = SimpleNamespace(read=lambda: b"{}", getcode=lambda: 200, headers={})
    client = GatewayRemoteClient(
        {
            "gateway_hostname": "https://gateway.example",
            "gateway_token": "token-value",
            "aap_max_retries": 1,
            "aap_retry_backoff_factor": 3,
        }
    )
    client.request.open = Mock(side_effect=[error, response])

    with patch("ansible_collections.ansible.platform.plugins.module_utils.gateway_remote.client.time.sleep") as sleep:
        status, headers, body = client.request_json("GET", "/api/gateway/v1/settings/all/")

    assert status == 200
    assert headers == {}
    assert body == {}
    assert client.request.open.call_count == 2
    sleep.assert_called_once_with(1.0)
