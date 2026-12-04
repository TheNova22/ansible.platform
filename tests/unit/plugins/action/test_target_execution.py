"""Tests for opt-in target-side Gateway resource dispatch."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from ansible.errors import AnsibleError
from ansible.plugins.action import ActionBase
from ansible_collections.ansible.platform.plugins.action.base_action import BaseResourceActionPlugin, ValidatedActionInput


class ExampleAction(BaseResourceActionPlugin):
    MODULE_NAME = "service_type"
    MODEL_CLASS = object


def _action(execution_location="target", transport="ssh"):
    action = ExampleAction.__new__(ExampleAction)
    action._task = MagicMock()
    action._task.args = {
        "execution_location": execution_location,
        "name": "remote-test",
        "new_name": "renamed-test",
        "state": "present",
        "aap_target_ca_bundle": "/etc/pki/ca-trust/extracted/pem/tls-ca-bundle.pem",
    }
    action._task.environment = []
    action._task.check_mode = False
    action._connection = SimpleNamespace(transport=transport)
    action._templar = SimpleNamespace(template=lambda value: value)
    action._display = MagicMock()
    action._display.verbosity = 0
    action._validate_action_input = MagicMock(
        return_value=ValidatedActionInput(
            argspec={"argument_spec": {"name": {}, "new_name": {}, "state": {}, "execution_location": {"aliases": []}}},
            validated_params={
                "name": "remote-test",
                "new_name": "renamed-test",
                "state": "present",
                "execution_location": execution_location,
                "aap_target_ca_bundle": "/etc/pki/ca-trust/extracted/pem/tls-ca-bundle.pem",
            },
            warnings=[],
        )
    )
    return action


def _gateway_config():
    return SimpleNamespace(
        base_url="https://gateway.internal:8446",
        username="admin",
        password="secret",
        oauth_token=None,
        verify_ssl=True,
        request_timeout=12.0,
        max_retries=None,
        retry_backoff_factor=None,
    )


def test_target_mode_dispatches_helper_over_ssh_without_local_manager():
    action = _action()
    result_from_target = {"changed": False, "failed": False, "service_type": {"name": "remote-test"}, "invocation": {"hidden": True}}

    with patch.object(ActionBase, "run", return_value={}):
        with patch.object(action, "_execute_module", return_value=result_from_target) as execute_module:
            with patch.object(action, "_get_or_spawn_manager", side_effect=AssertionError("local manager must not start")):
                with patch(
                    "ansible_collections.ansible.platform.plugins.plugin_utils.platform.config.extract_gateway_config",
                    return_value=_gateway_config(),
                ):
                    result = action.run(task_vars={})

    assert result["changed"] is False
    assert "invocation" not in result
    execute_module.assert_called_once()
    assert execute_module.call_args.kwargs["module_name"] == "ansible.platform.gateway_resource"
    module_args = execute_module.call_args.kwargs["module_args"]
    assert module_args["resource"] == "service_type"
    assert module_args["resource_data"] == {"name": "remote-test", "new_name": "renamed-test", "state": "present"}
    assert module_args["gateway_hostname"] == "https://gateway.internal:8446"
    assert module_args["aap_target_ca_bundle"] == "/etc/pki/ca-trust/extracted/pem/tls-ca-bundle.pem"


def test_target_mode_requires_ssh_connection():
    action = _action(transport="ansible.platform.http")

    with patch.object(ActionBase, "run", return_value={}):
        with pytest.raises(AnsibleError, match="requires an SSH connection"):
            action._run_target_module_if_requested(task_vars={})


def test_controller_mode_does_not_dispatch_remote_helper():
    action = _action(execution_location="controller")

    assert action._run_target_module_if_requested(task_vars={}) is None
    action._execute_module = MagicMock()
    action._execute_module.assert_not_called()
