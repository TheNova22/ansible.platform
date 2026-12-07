from unittest.mock import MagicMock

from ansible_collections.ansible.platform.plugins.modules import platform_settings


def test_main_reports_execution_host(monkeypatch):
    ansible_module = MagicMock()
    ansible_module.params = {
        "settings": {"EXAMPLE_SETTING": "value"},
        "gateway_hostname": "https://gateway.example.test",
        "gateway_username": "api-user",
        "gateway_password": "api-password",
        "gateway_token": None,
        "gateway_validate_certs": True,
        "gateway_ca_bundle": None,
        "gateway_request_timeout": 10.0,
        "gateway_max_retries": None,
        "gateway_retry_backoff_factor": None,
    }
    ansible_module.check_mode = False
    monkeypatch.setattr(platform_settings, "AnsibleModule", lambda **kwargs: ansible_module)

    client = MagicMock()
    client.update_settings.return_value = {"changed": False, "failed": False, "settings": {}}
    monkeypatch.setattr(platform_settings, "GatewayRemoteClient", lambda **kwargs: client)
    monkeypatch.setattr(platform_settings.socket, "gethostname", lambda: "gateway-node")

    platform_settings.main()

    client.update_settings.assert_called_once_with({"EXAMPLE_SETTING": "value"}, check_mode=False)
    ansible_module.exit_json.assert_called_once_with(changed=False, failed=False, settings={}, execution_host="gateway-node")
