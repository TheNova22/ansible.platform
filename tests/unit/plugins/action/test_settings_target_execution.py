from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from ansible.errors import AnsibleError
from ansible.plugins.action import ActionBase
from ansible_collections.ansible.platform.plugins.action.base_action import BaseResourceActionPlugin, ValidatedActionInput
from ansible_collections.ansible.platform.plugins.action.settings import ActionModule


class TestSettingsTargetExecution(unittest.TestCase):
    def make_action(self, transport="ssh"):
        action = object.__new__(ActionModule)
        action._task = SimpleNamespace(
            args={
                "execution_location": "target",
                "settings": {"SETTING_A": "new"},
                "aap_hostname": "https://gateway.example.test:8446",
                "aap_username": "api-user",
                "aap_password": "api-password",
                "aap_target_ca_bundle": "/etc/pki/target-ca.pem",
            },
            environment=[],
        )
        action._connection = SimpleNamespace(transport=transport)
        action._display = Mock()
        action._validate_action_input = Mock(
            return_value=ValidatedActionInput(
                argspec={"argument_spec": {}},
                validated_params={
                    "execution_location": "target",
                    "settings": {"SETTING_A": "new"},
                    "aap_target_ca_bundle": "/etc/pki/target-ca.pem",
                },
                warnings=[],
            )
        )
        action._execute_module = Mock(return_value={"changed": True, "invocation": {"module_args": "removed"}})
        return action

    def test_target_mode_invokes_the_entity_module_without_manager_setup(self):
        action = self.make_action()

        with patch.object(ActionBase, "run", return_value={}):
            result = BaseResourceActionPlugin._run_target_module_if_requested(action, task_vars={})

        self.assertTrue(result["changed"])
        self.assertNotIn("invocation", result)
        action._execute_module.assert_called_once()
        call = action._execute_module.call_args.kwargs
        self.assertEqual(call["module_name"], "ansible.platform.platform_settings")
        self.assertEqual(call["module_args"]["settings"], {"SETTING_A": "new"})
        self.assertEqual(call["module_args"]["gateway_hostname"], "https://gateway.example.test:8446")
        self.assertEqual(call["module_args"]["gateway_ca_bundle"], "/etc/pki/target-ca.pem")
        self.assertNotIn("aap_password", call["module_args"])

    def test_target_mode_rejects_non_ssh_connections(self):
        action = self.make_action(transport="local")

        with patch.object(ActionBase, "run", return_value={}):
            with self.assertRaisesRegex(AnsibleError, "requires an SSH connection"):
                BaseResourceActionPlugin._run_target_module_if_requested(action, task_vars={})

        action._execute_module.assert_not_called()


if __name__ == "__main__":
    unittest.main()
