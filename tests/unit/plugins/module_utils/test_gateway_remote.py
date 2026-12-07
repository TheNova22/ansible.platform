from __future__ import annotations

import json
import unittest
from unittest.mock import patch

from ansible_collections.ansible.platform.plugins.module_utils.gateway_remote_engine import GatewayRemoteClient


class FakeResponse:
    def __init__(self, value):
        self._body = json.dumps(value).encode("utf-8")

    def read(self):
        return self._body

    def getcode(self):
        return 200


class FakeRequest:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def open(self, method, url, **kwargs):
        self.calls.append((method, url, kwargs))
        return FakeResponse(self.responses.pop(0))


class TestGatewayRemoteSettings(unittest.TestCase):
    def make_client(self, request):
        return GatewayRemoteClient(
            hostname="https://gateway.example.test:8446",
            username="api-user",
            password="api-password",
            request=request,
        )

    def test_unchanged_settings_do_not_write(self):
        request = FakeRequest([{"SETTING_A": "same", "SETTING_B": "keep"}])

        result = self.make_client(request).update_settings({"SETTING_A": "same"})

        self.assertFalse(result["changed"])
        self.assertFalse(result["failed"])
        self.assertEqual(result["settings"]["settings"], {"SETTING_A": "same", "SETTING_B": "keep"})
        self.assertEqual(result["settings"]["old_values"], {})
        self.assertEqual(len(request.calls), 1)
        self.assertEqual(request.calls[0][0], "GET")

    def test_update_writes_only_changed_keys_and_returns_current_settings(self):
        request = FakeRequest(
            [
                {"SETTING_A": "old", "SETTING_B": "keep"},
                {"SETTING_A": "new", "SETTING_B": "keep"},
            ]
        )

        result = self.make_client(request).update_settings({"SETTING_A": "new", "SETTING_B": "keep"})

        self.assertTrue(result["changed"])
        self.assertEqual(request.calls[1][0], "PUT")
        self.assertEqual(json.loads(request.calls[1][2]["data"].decode("utf-8")), {"SETTING_A": "new"})
        self.assertEqual(result["settings"]["settings"], {"SETTING_A": "new", "SETTING_B": "keep"})
        self.assertEqual(result["settings"]["old_values"], {"SETTING_A": "old"})
        self.assertEqual(result["settings"]["new_values"], {"SETTING_A": "new"})

    def test_check_mode_reports_change_without_writing(self):
        request = FakeRequest([{"SETTING_A": "old"}])

        result = self.make_client(request).update_settings({"SETTING_A": "new"}, check_mode=True)

        self.assertTrue(result["changed"])
        self.assertEqual(len(request.calls), 1)
        self.assertEqual(result["settings"]["settings"], {"SETTING_A": "old"})

    def test_client_uses_target_ca_bundle_and_basic_auth(self):
        with patch("ansible_collections.ansible.platform.plugins.module_utils.gateway_remote_engine.Request") as request_class:
            GatewayRemoteClient(
                hostname="https://gateway.example.test:8446",
                username="api-user",
                password="api-password",
                validate_certs=True,
                ca_bundle="/etc/pki/target-ca.pem",
            )

        kwargs = request_class.call_args.kwargs
        self.assertEqual(kwargs["ca_path"], "/etc/pki/target-ca.pem")
        self.assertTrue(kwargs["validate_certs"])
        self.assertTrue(kwargs["headers"]["Authorization"].startswith("Basic "))


if __name__ == "__main__":
    unittest.main()
