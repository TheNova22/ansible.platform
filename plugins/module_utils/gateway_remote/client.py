"""Small Ansible-module-safe HTTP client for Gateway resource operations."""

from __future__ import annotations

import base64
import json
import re
import time
from http.cookiejar import CookieJar
from urllib.parse import urlencode, urljoin, urlsplit

from ansible.module_utils.six.moves.urllib.error import HTTPError, URLError
from ansible.module_utils.urls import ConnectionError as AnsibleConnectionError
from ansible.module_utils.urls import Request, SSLValidationError


class GatewayAPIError(Exception):
    """An HTTP or transport error returned by Gateway."""

    def __init__(self, message: str, status_code: int | None = None):
        super().__init__(message)
        self.status_code = status_code


class GatewayRemoteClient:
    """Authenticated Gateway client using only Ansible's bundled URL utility."""

    def __init__(self, params: dict):
        self.base_url = str(params["gateway_hostname"]).rstrip("/")
        if not self.base_url.startswith(("https://", "http://")):
            self.base_url = f"https://{self.base_url}"
        self.validate_certs = params.get("gateway_validate_certs", True)
        self.ca_bundle = params.get("aap_target_ca_bundle")
        self.timeout = params.get("gateway_request_timeout", 10.0)
        self.retries = params.get("aap_max_retries")
        self.retry_backoff = params.get("aap_retry_backoff_factor") or 2

        token = params.get("gateway_token")
        if isinstance(token, dict):
            token = token.get("token")
        username = params.get("gateway_username")
        password = params.get("gateway_password")
        if token:
            authorization = f"Bearer {token}"
        elif username is not None and password is not None:
            raw = f"{username}:{password}".encode("utf-8")
            authorization = "Basic " + base64.b64encode(raw).decode("ascii")
        else:
            raise ValueError("Either Gateway token or username/password credentials must be provided")

        self.headers = {
            "Authorization": authorization,
            "Accept": "application/json",
            "Content-Type": "application/json",
            "User-Agent": "Ansible Platform Collection remote Gateway resource module",
            "X-API-Version": "1",
        }
        self.request = Request(
            headers=self.headers,
            cookies=CookieJar(),
            timeout=self.timeout,
            validate_certs=self.validate_certs,
            ca_path=self.ca_bundle,
            force_basic_auth=True,
        )

    def ensure_v1(self) -> None:
        """Confirm the Gateway v1 API used by the supported resource adapters."""
        try:
            status, headers, _ = self.get("/api/gateway/v1/ping/")
            if status < 400:
                raw_version = headers.get("x-api-version", "").lstrip("v")
                if not raw_version or raw_version.split(".", 1)[0] == "1":
                    return
        except GatewayAPIError:
            pass

        status, headers, body = self.get("/api/gateway/")
        if status >= 400:
            raise GatewayAPIError(f"Could not detect a supported Gateway API version (HTTP {status})", status)
        raw_version = headers.get("x-api-version", "").lstrip("v")
        current_version = body.get("current_version", "") if isinstance(body, dict) else ""
        match = re.search(r"/v(\d+)(?:\.\d+)?/?$", str(current_version))
        version = raw_version.split(".", 1)[0] if raw_version else (match.group(1) if match else "")
        available = body.get("available_versions", {}) if isinstance(body, dict) else {}
        if version == "1" or any(str(key).lstrip("v").split(".", 1)[0] == "1" for key in available):
            return
        raise GatewayAPIError("This remote Gateway resource helper supports Gateway API v1, but v1 was not advertised")

    def _url(self, path: str, query: dict | None = None) -> str:
        url = path if path.startswith(("https://", "http://")) else self.base_url + "/" + path.lstrip("/")
        if query:
            separator = "&" if "?" in url else "?"
            url += separator + urlencode(query, doseq=True)
        return url

    @staticmethod
    def _safe_target(url: str) -> str:
        """Return a request path without URL credentials or query values."""
        parsed = urlsplit(url)
        return parsed.path or "/"

    def _retry_delay(self, attempt: int) -> float:
        try:
            return min(60.0, float(self.retry_backoff) ** attempt)
        except OverflowError:
            return 60.0

    def request_json(self, method: str, path: str, query: dict | None = None, payload: dict | None = None, allow_404: bool = False):
        """Make a JSON request and return status, headers, and decoded body."""
        url = self._url(path, query)
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        attempts = 1 if method.upper() == "POST" else (3 if self.retries is None else max(1, int(self.retries) + 1))
        last_error = None
        for attempt in range(attempts):
            try:
                response = self.request.open(
                    method.upper(),
                    url,
                    data=data,
                    timeout=self.timeout,
                    validate_certs=self.validate_certs,
                    ca_path=self.ca_bundle,
                    headers=self.headers,
                    force_basic_auth=True,
                    follow_redirects="all",
                    unredirected_headers=["Authorization"],
                )
                raw = response.read()
                try:
                    body = json.loads(raw.decode("utf-8")) if raw else {}
                except (UnicodeDecodeError, ValueError) as exc:
                    raise GatewayAPIError(f"Gateway API {method.upper()} {self._safe_target(url)} returned invalid JSON") from exc
                return response.getcode(), {key.lower(): value for key, value in response.headers.items()}, body
            except HTTPError as exc:
                # Gateway error bodies can echo submitted values, including
                # secrets from settings. Keep them out of Ansible failures.
                if allow_404 and exc.code == 404:
                    exc.close()
                    return 404, dict(exc.headers.items()) if exc.headers else {}, {}
                if (exc.code >= 500 or exc.code in (408, 429)) and attempt + 1 < attempts:
                    exc.close()
                    time.sleep(self._retry_delay(attempt))
                    continue
                exc.close()
                message = f"Gateway API {method.upper()} {self._safe_target(url)} failed with HTTP {exc.code}"
                raise GatewayAPIError(message, exc.code) from exc
            except (AnsibleConnectionError, SSLValidationError, URLError, TimeoutError, OSError) as exc:
                last_error = exc
                if attempt + 1 < attempts:
                    time.sleep(self._retry_delay(attempt))
                    continue
                raise GatewayAPIError(f"Gateway API request {method.upper()} {self._safe_target(url)} failed: {exc}") from exc
        raise GatewayAPIError(f"Gateway API request failed: {last_error}")

    def get(self, path: str, query: dict | None = None):
        return self.request_json("GET", path, query=query, allow_404=True)

    def paginated(self, path: str, query: dict | None = None) -> list[dict]:
        """Return every object from a Gateway paginated endpoint."""
        url = self._url(path, query)
        results = []
        visited = set()
        while url:
            if url in visited:
                raise GatewayAPIError(f"Gateway API returned a pagination loop at {url}")
            visited.add(url)
            base = urlsplit(self.base_url)
            page = urlsplit(url)
            if page.netloc and (page.scheme, page.netloc) != (base.scheme, base.netloc):
                raise GatewayAPIError("Gateway API pagination attempted to change request origin")
            status, _, body = self.request_json("GET", url)
            if status >= 400:
                raise GatewayAPIError(f"Gateway API list request failed with HTTP {status}", status)
            if not isinstance(body, dict):
                raise GatewayAPIError("Gateway API list response was not a JSON object")
            page_results = body.get("results", [])
            if not isinstance(page_results, list):
                raise GatewayAPIError("Gateway API list response did not contain a results list")
            results.extend(item for item in page_results if isinstance(item, dict))
            next_page = body.get("next")
            url = urljoin(url, next_page) if next_page else None
        return results

