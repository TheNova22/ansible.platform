# -*- coding: utf-8 -*-

from __future__ import absolute_import, division, print_function

__metaclass__ = type


class ModuleDocFragment(object):
    DOCUMENTATION = r"""
options:
  execution_location:
    description:
    - Where the resource operation runs.
    - C(controller) preserves the action plugin's current behavior.
    - C(target) runs the resource helper module on the managed Gateway host over SSH.
    type: str
    choices: [controller, target]
    default: controller
  aap_target_ca_bundle:
    description:
    - Path on the managed Gateway host to a PEM CA bundle used when validating the Gateway API certificate.
    - This option is used only when C(execution_location=target).
    type: path
"""
