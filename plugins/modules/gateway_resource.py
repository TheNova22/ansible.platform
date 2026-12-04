#!/usr/bin/python
# -*- coding: utf-8 -*-

"""Internal target-side helper used by Gateway resource action plugins."""

from __future__ import absolute_import, division, print_function

__metaclass__ = type

from ansible.module_utils.basic import AnsibleModule
from ansible_collections.ansible.platform.plugins.module_utils.gateway_remote.engine import run_gateway_resource

DOCUMENTATION = r"""
---
module: gateway_resource
short_description: Internal target-side Gateway resource executor.
description:
  - Internal helper invoked by supported ansible.platform Gateway action plugins.
  - Runs on the managed Gateway host and calls its configured Gateway API endpoint.
options:
  resource:
    description:
      - Gateway resource type handled by this internal helper.
    type: str
    required: true
    choices: [settings, http_port, service_type, service_cluster, service_node, service, route]
  resource_data:
    description:
      - Validated resource fields and state directives from the public action plugin.
    type: dict
    required: true
    no_log: true
  provided_fields:
    description:
      - Original field names supplied by the playbook for resource-specific update behavior.
    type: list
    elements: str
    default: []
  gateway_hostname:
    description:
      - URL or hostname of the Gateway API endpoint.
    type: str
    required: true
  gateway_username:
    description:
      - Gateway API username for basic authentication.
    type: str
    no_log: true
  gateway_password:
    description:
      - Gateway API password for basic authentication.
    type: str
    no_log: true
  gateway_token:
    description:
      - Gateway API bearer token.
    type: raw
    no_log: true
  gateway_validate_certs:
    description:
      - Whether to validate the Gateway API TLS certificate.
    type: bool
    default: true
  gateway_request_timeout:
    description:
      - Timeout in seconds for Gateway API requests.
    type: float
    default: 10.0
  aap_target_ca_bundle:
    description:
      - PEM CA bundle path on the managed host.
    type: path
  aap_max_retries:
    description:
      - Number of retries after transient Gateway API failures.
    type: int
  aap_retry_backoff_factor:
    description:
      - Exponential backoff factor for transient Gateway API failures.
    type: int
...
"""


def main():
    argument_spec = {
        "resource": {
            "type": "str",
            "required": True,
            "choices": ["settings", "http_port", "service_type", "service_cluster", "service_node", "service", "route"],
        },
        "resource_data": {"type": "dict", "required": True, "no_log": True},
        "provided_fields": {"type": "list", "elements": "str", "default": []},
        "gateway_hostname": {"type": "str", "required": True},
        "gateway_username": {"type": "str", "no_log": True},
        "gateway_password": {"type": "str", "no_log": True},
        "gateway_token": {"type": "raw", "no_log": True},
        "gateway_validate_certs": {"type": "bool", "default": True},
        "gateway_request_timeout": {"type": "float", "default": 10.0},
        "aap_target_ca_bundle": {"type": "path"},
        "aap_max_retries": {"type": "int"},
        "aap_retry_backoff_factor": {"type": "int"},
    }
    module = AnsibleModule(
        argument_spec=argument_spec,
        supports_check_mode=True,
    )
    try:
        result = run_gateway_resource(module.params, module.check_mode)
    except Exception as exc:
        module.fail_json(msg=str(exc))
    module.exit_json(**result)


if __name__ == "__main__":
    main()

