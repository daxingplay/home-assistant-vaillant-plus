"""Compatibility helpers across Home Assistant pytest plugin generations.

Home Assistant <= 2026.10 uses `pytest-homeassistant-custom-component`;
Home Assistant >= 2026.11 ships the official `pytest-homeassistant` package.
"""
from __future__ import annotations

try:
    from pytest_homeassistant.common import MockConfigEntry
except ImportError:
    from pytest_homeassistant_custom_component.common import MockConfigEntry

__all__ = ["MockConfigEntry"]
