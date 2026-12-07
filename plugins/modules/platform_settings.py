#!/usr/bin/python
# -*- coding: utf-8 -*-

# (c) 2026, Ansible Platform Collection Contributors
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)

"""Target-side helper used by the ansible.platform.settings action plugin."""

from __future__ import absolute_import, division, print_function

__metaclass__ = type

DOCUMENTATION = r"""
---
module: platform_settings
author: Red Hat (@RedHatOfficial)
short_description: Apply Gateway settings from the managed Gateway host.
description:
  - Internal target-side module invoked by C(ansible.platform.settings) when
    C(execution_location=target) is selected.
options:
  settings:
    description: Settings keys and values to apply.
    type: dict
    required: true
  gateway_hostname:
    description: Gateway API URL.
    type: str
    required: true
  gateway_username:
    description: Gateway API username when using basic authentication.
    type: str
  gateway_password:
    description: Gateway API password when using basic authentication.
    type: str
  gateway_token:
    description: Gateway API bearer token.
    type: raw
  gateway_validate_certs:
    description: Validate the Gateway API TLS certificate.
    type: bool
    default: true
  gateway_ca_bundle:
    description: PEM CA bundle path on the managed Gateway host.
    type: path
  gateway_request_timeout:
    description: Request timeout in seconds.
    type: float
    default: 10.0
  gateway_max_retries:
    description: Retries after the initial request for transient failures.
    type: int
  gateway_retry_backoff_factor:
    description: Exponential backoff factor for transient retries.
    type: int
notes:
  - This helper is not intended for direct playbook use; call C(ansible.platform.settings).
"""

EXAMPLES = """
Internal helper; use ansible.platform.settings with execution_location: target.
"""

RETURN = r"""
execution_host:
  description: Hostname of the managed node that executed this helper module.
  returned: always
  type: str
"""

import socket

from ansible.module_utils.basic import AnsibleModule
from ansible_collections.ansible.platform.plugins.module_utils.gateway_remote_engine import GatewayRemoteClient, GatewayRemoteError


def main():
    argument_spec = {
        "settings": {"type": "dict", "required": True},
        "gateway_hostname": {"type": "str", "required": True},
        "gateway_username": {"type": "str"},
        "gateway_password": {"type": "str", "no_log": True},
        "gateway_token": {"type": "raw", "no_log": True},
        "gateway_validate_certs": {"type": "bool", "default": True},
        "gateway_ca_bundle": {"type": "path"},
        "gateway_request_timeout": {"type": "float", "default": 10.0},
        "gateway_max_retries": {"type": "int", "default": None},
        "gateway_retry_backoff_factor": {"type": "int", "default": None},
    }
    module = AnsibleModule(argument_spec=argument_spec, supports_check_mode=True)
    params = module.params

    try:
        client = GatewayRemoteClient(
            hostname=params["gateway_hostname"],
            username=params.get("gateway_username"),
            password=params.get("gateway_password"),
            token=params.get("gateway_token"),
            validate_certs=params["gateway_validate_certs"],
            ca_bundle=params.get("gateway_ca_bundle"),
            request_timeout=params["gateway_request_timeout"],
            max_retries=params.get("gateway_max_retries"),
            retry_backoff_factor=params.get("gateway_retry_backoff_factor"),
        )
        result = client.update_settings(params["settings"], check_mode=module.check_mode)
    except GatewayRemoteError as exc:
        module.fail_json(msg=str(exc))
    except Exception as exc:
        module.fail_json(msg="Failed to apply Gateway settings: %s" % exc)

    result["execution_host"] = socket.gethostname()
    module.exit_json(**result)


if __name__ == "__main__":
    main()
