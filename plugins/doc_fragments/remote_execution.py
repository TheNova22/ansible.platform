# -*- coding: utf-8 -*-

from __future__ import absolute_import, division, print_function

__metaclass__ = type


class ModuleDocFragment:
    """Options for choosing where a Gateway API request is executed."""

    DOCUMENTATION = r"""
options:
  execution_location:
    description:
      - Where the Gateway API request is executed.
      - C(controller) preserves the collection's action-plugin execution path.
      - C(target) runs the request module on the managed Gateway host over its SSH connection.
    type: str
    choices: [controller, target]
    default: controller
  aap_target_ca_bundle:
    description:
      - Path on the managed Gateway host to a PEM file containing trusted CA certificates.
      - Used only when C(execution_location=target) and certificate validation is enabled.
    type: path
"""

