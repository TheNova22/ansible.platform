#!/usr/bin/python
# -*- coding: utf-8 -*-

# (c) 2026, Ansible Platform Collection Contributors
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)

from __future__ import absolute_import, division, print_function

__metaclass__ = type

DOCUMENTATION = r"""
---
module: installer_gateway_settings
short_description: Modify Automation Gateway settings from the Gateway host
description:
  - Manages Gateway settings through the Gateway v1 settings endpoint.
  - This focused module is intended for the containerized installer post-install
    workflow and runs its HTTP requests on the managed host.
options:
  settings:
    description:
      - Mapping of Gateway settings to apply.
      - Values are treated as sensitive and are omitted from module output.
    type: dict
    required: true
    no_log: true
  gateway_hostname:
    description:
      - URL to Automation Gateway.
      - Defaults to the C(GATEWAY_HOSTNAME) or C(AAP_HOSTNAME) environment
        variable, then C(127.0.0.1), matching the C(ansible.platform.settings)
        module authentication helper.
    type: str
    aliases: [aap_hostname]
  gateway_username:
    description:
      - Username for Automation Gateway.
      - Defaults to the C(GATEWAY_USERNAME) or C(AAP_USERNAME) environment
        variable when not supplied.
    type: str
    aliases: [aap_username]
  gateway_password:
    description:
      - Password for Automation Gateway.
      - Defaults to the C(GATEWAY_PASSWORD) or C(AAP_PASSWORD) environment
        variable when not supplied.
    type: str
    no_log: true
    aliases: [aap_password]
  gateway_token:
    description:
      - Gateway API token, either as a string or a mapping containing C(token).
      - Defaults to the C(GATEWAY_API_TOKEN) or C(AAP_TOKEN) environment
        variable when not supplied.
    type: raw
    no_log: true
    aliases: [aap_token]
  gateway_validate_certs:
    description:
      - Whether to validate the Gateway TLS certificate.
      - Defaults to the C(GATEWAY_VERIFY_SSL) or C(AAP_VALIDATE_CERTS)
        environment variable when not supplied.
    type: bool
    aliases: [validate_certs, aap_validate_certs]
  gateway_ca_path:
    description:
      - Path on the managed host to a PEM file containing trusted CA certificates.
      - This is read by the target-side module, unlike C(aap_ca_bundle) on the
        action-plugin modules, which is read on the Ansible control node.
    type: path
  gateway_request_timeout:
    description:
      - Timeout in seconds for Gateway API requests.
      - Defaults to the C(GATEWAY_REQUEST_TIMEOUT) or C(AAP_REQUEST_TIMEOUT)
        environment variable when not supplied.
    type: float
    aliases: [request_timeout, aap_request_timeout]
attributes:
  check_mode:
    support: full
  diff_mode:
    support: full
author:
  - Ansible Platform Collection Contributors
"""

EXAMPLES = r"""
- name: Configure Gateway settings from the Gateway host
  ansible.platform.installer_gateway_settings:
    gateway_hostname: https://gateway.example.com:443
    gateway_username: admin
    gateway_password: '{{ gateway_admin_password }}'
    gateway_validate_certs: true
    gateway_ca_path: /etc/ansible-automation-platform/extracted/pem/tls-ca-bundle.pem
    settings:
      custom_login_info: Managed by the installer
"""

RETURN = r"""
old_values:
  description: Existing values for settings that changed; sensitive strings are redacted.
  returned: always
  type: dict
new_values:
  description: Requested values for settings that changed; sensitive strings are redacted.
  returned: always
  type: dict
"""

from ansible_collections.ansible.platform.plugins.module_utils.aap_module import AAPModule


def _register_sensitive_values(module, value):
    if isinstance(value, dict):
        for child in value.values():
            _register_sensitive_values(module, child)
    elif isinstance(value, (list, tuple, set)):
        for child in value:
            _register_sensitive_values(module, child)
    elif isinstance(value, str) and value:
        module.no_log_values.add(value)


def main():
    module = AAPModule(
        argument_spec=dict(
            settings=dict(required=True, type="dict", no_log=True),
            gateway_ca_path=dict(type="path"),
        )
    )

    requested_settings = module.params["settings"]
    existing_settings = module.get_endpoint("settings/all")["json"]
    result = {"changed": False, "old_values": {}, "new_values": {}}

    for name, requested_value in requested_settings.items():
        if name not in existing_settings or existing_settings[name] != requested_value:
            result["old_values"][name] = existing_settings.get(name)
            result["new_values"][name] = requested_value

    for old_value in result["old_values"].values():
        _register_sensitive_values(module, old_value)

    if module._diff:
        result["diff"] = {"before": result["old_values"], "after": result["new_values"]}

    if not result["new_values"]:
        module.exit_json(**result)

    if module.check_mode:
        result["changed"] = True
        module.exit_json(**result)

    response = module.make_request(
        "PUT",
        module.build_url("settings/all"),
        data=requested_settings,
    )
    if response["status_code"] != 200:
        response_json = response.get("json") or {}
        if isinstance(response_json, dict) and "__all__" in response_json:
            module.fail_json(msg=response_json["__all__"])
        module.fail_json(msg="Unable to update Gateway settings (HTTP %s)" % response["status_code"])

    result["changed"] = True
    module.exit_json(**result)


if __name__ == "__main__":
    main()
