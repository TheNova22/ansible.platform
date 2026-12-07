# -*- coding: utf-8 -*-

"""Shared, transport-independent Gateway settings behavior."""

from __future__ import absolute_import, division, print_function

__metaclass__ = type

from typing import Optional

SETTINGS_ENDPOINT = "/api/gateway/v1/settings/all/"


def plan_settings_update(current: dict, requested: dict) -> dict:
    """Return changed Gateway settings and their prior values."""
    changes = {key: value for key, value in requested.items() if str(current.get(key)) != str(value)}
    return {
        "changed": bool(changes),
        "old_values": {key: current.get(key) for key in changes},
        "new_values": changes,
    }


def build_settings_result(plan: dict, current: dict, updated: Optional[dict] = None, check_mode: bool = False) -> dict:
    """Format the shared settings result, including check-mode read state."""
    result = dict(plan)
    if updated is not None:
        result["settings"] = updated
    elif not plan["changed"] or check_mode:
        result["settings"] = current
    return result


def build_settings_task_result(settings_result: dict) -> dict:
    """Format the public module result shared by controller and target paths."""
    return {
        "changed": settings_result["changed"],
        "failed": False,
        "settings": {key: settings_result[key] for key in ("settings", "old_values", "new_values", "changed") if key in settings_result},
    }
