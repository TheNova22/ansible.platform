# -*- coding: utf-8 -*-

"""Remote-safe Gateway API client and resource helpers.

This module is imported by ordinary Ansible modules executed on a Gateway host.
Keep its imports within ansible.module_utils and the Python standard library so
Ansible can package it with each remote module.
"""

from __future__ import absolute_import, division, print_function

__metaclass__ = type

import base64
import json
import time
from typing import Any, Dict, Optional
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse

from ansible.module_utils.urls import ConnectionError, Request, SSLValidationError
from ansible_collections.ansible.platform.plugins.module_utils.gateway_settings import (
    SETTINGS_ENDPOINT,
    build_settings_result,
    build_settings_task_result,
    plan_settings_update,
)


class GatewayRemoteError(Exception):
    """Error from a target-side Gateway API operation."""


class GatewayRemoteClient:
    """Small API client for module execution on the Gateway host."""

    def __init__(
        self,
        hostname: str,
        username: Optional[str] = None,
        password: Optional[str] = None,
        token: Optional[Any] = None,
        validate_certs: bool = True,
        ca_bundle: Optional[str] = None,
        request_timeout: float = 10.0,
        max_retries: Optional[int] = None,
        retry_backoff_factor: Optional[int] = None,
        request: Optional[Request] = None,
    ):
        if not hostname:
            raise GatewayRemoteError("gateway_hostname is required for target execution")

        parsed = urlparse(hostname if "://" in hostname else "https://%s" % hostname)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            raise GatewayRemoteError("gateway_hostname must be a valid HTTP or HTTPS URL")
        self.base_url = "%s://%s%s" % (parsed.scheme, parsed.netloc, parsed.path.rstrip("/"))
        self.validate_certs = validate_certs
        self.ca_bundle = ca_bundle
        self.request_timeout = request_timeout
        self.max_retries = max_retries
        self.retry_enabled = max_retries is not None or retry_backoff_factor is not None
        if max_retries is not None and max_retries < 0:
            raise GatewayRemoteError("gateway_max_retries must be zero or greater")
        if retry_backoff_factor is not None and retry_backoff_factor < 1:
            raise GatewayRemoteError("gateway_retry_backoff_factor must be one or greater")
        self.retry_backoff_factor = 2 if retry_backoff_factor is None else retry_backoff_factor

        if isinstance(token, dict):
            token = token.get("token")
        headers = {
            "Accept": "application/json",
            "Content-Type": "application/json",
        }
        if token:
            headers["Authorization"] = "Bearer %s" % token
        elif username and password:
            basic = base64.b64encode(("%s:%s" % (username, password)).encode("utf-8")).decode("ascii")
            headers["Authorization"] = "Basic %s" % basic
        else:
            raise GatewayRemoteError("Provide gateway_token or both gateway_username and gateway_password")

        self.request = request or Request(
            headers=headers,
            timeout=request_timeout,
            validate_certs=validate_certs,
            ca_path=ca_bundle,
        )

    def request_json(self, method: str, path: str, payload: Optional[dict] = None) -> Dict[str, Any]:
        """Send one JSON request and return its decoded object."""
        url = self.base_url + path
        data = None if payload is None else json.dumps(payload).encode("utf-8")
        attempts = self._attempt_count()

        for attempt in range(attempts):
            try:
                response = self.request.open(
                    method,
                    url,
                    data=data,
                    timeout=self.request_timeout,
                    validate_certs=self.validate_certs,
                    ca_path=self.ca_bundle,
                )
                body = response.read()
                status = response.getcode()
                if status >= 400:
                    raise GatewayRemoteError("Gateway API returned HTTP %s for %s %s" % (status, method, path))
                if not body:
                    return {}
                decoded = json.loads(body.decode("utf-8"))
                if not isinstance(decoded, dict):
                    raise GatewayRemoteError("Gateway API returned a non-object response for %s %s" % (method, path))
                return decoded
            except SSLValidationError as exc:
                raise GatewayRemoteError("Could not validate the Gateway API TLS certificate: %s" % exc) from exc
            except HTTPError as exc:
                if self._is_transient_status(exc.code) and attempt + 1 < attempts:
                    self._wait_before_retry(attempt)
                    continue
                raise GatewayRemoteError("Gateway API returned HTTP %s for %s %s" % (exc.code, method, path)) from exc
            except (ConnectionError, URLError, TimeoutError) as exc:
                if attempt + 1 < attempts:
                    self._wait_before_retry(attempt)
                    continue
                raise GatewayRemoteError("Could not connect to the Gateway API: %s" % exc) from exc
            except GatewayRemoteError:
                raise
            except (ValueError, UnicodeError) as exc:
                raise GatewayRemoteError("Could not decode the Gateway API response") from exc

        raise GatewayRemoteError("Gateway API request failed after retries")

    def update_settings(self, requested: dict, check_mode: bool = False) -> dict:
        """Compare and update only changed Gateway settings."""
        current = self.request_json("GET", SETTINGS_ENDPOINT)
        plan = plan_settings_update(current, requested)
        changes = plan["new_values"]
        updated = current

        if changes and not check_mode:
            response = self.request_json("PUT", SETTINGS_ENDPOINT, changes)
            # The Gateway normally returns the complete settings mapping. Keep a
            # useful result if a version returns an empty or partial response.
            updated = dict(current)
            updated.update(changes)
            updated.update(response)

        settings_result = build_settings_result(
            plan,
            current,
            updated=updated if changes and not check_mode else None,
            check_mode=check_mode,
        )
        return build_settings_task_result(settings_result)

    def _attempt_count(self) -> int:
        if not self.retry_enabled:
            return 1
        retries = 2 if self.max_retries is None else self.max_retries
        if retries < 0:
            raise GatewayRemoteError("gateway_max_retries must be zero or greater")
        return retries + 1

    @staticmethod
    def _is_transient_status(status: int) -> bool:
        return status in (500, 502, 503, 504)

    def _wait_before_retry(self, attempt: int) -> None:
        delay = 1.0
        for _ in range(attempt):
            delay = min(delay * self.retry_backoff_factor, 60.0)
        time.sleep(delay)
