"""Helpers for indexing and resolving Vaillant cloud fault codes."""
from __future__ import annotations

from typing import Any

FAULT_LIST_KEYS = frozenset(
    {
        *(f"Fault_List_{i}" for i in range(1, 6)),
        *(f"Gateway_Fault_List_{i}" for i in range(1, 6)),
    }
)

_NO_FAULT_VALUES = frozenset({"", "0", "00", "255", "none", "null"})


def _join_text(value: Any) -> str | None:
    """Normalize a string or list of strings into a single readable string."""
    if isinstance(value, str):
        text = value.strip()
        return text or None
    if isinstance(value, list):
        parts = [str(item).strip() for item in value if item is not None and str(item).strip()]
        return "\n".join(parts) if parts else None
    return None


def _normalize_code_keys(raw_code: Any) -> list[str]:
    """Return canonical lookup keys for a fault code (e.g. 'F.22' -> ['F.22', 'F22', '22'])."""
    if raw_code is None:
        return []
    text = str(raw_code).strip().upper()
    if not text or text.lower() in _NO_FAULT_VALUES:
        return []

    keys = [text]
    if text.startswith("F."):
        bare = text[2:]
        if bare:
            keys.extend([f"F{bare}", bare])
    elif text.startswith("F") and len(text) > 1 and text[1:].isdigit():
        bare = text[1:]
        keys.extend([f"F.{bare}", bare])
    elif text.isdigit():
        keys.extend([f"F.{text}", f"F{text}"])
    return keys


def _extract_entry(item: dict[str, Any]) -> dict[str, Any] | None:
    """Extract normalized fault details from one cloud fault code record."""
    vo = item.get("faultCodeVO") if isinstance(item.get("faultCodeVO"), dict) else {}
    code = (
        item.get("faultCode")
        or item.get("code")
        or item.get("errorCode")
        or vo.get("faultCode")
    )
    if code is None:
        return None

    description = _join_text(
        item.get("faultName")
        or item.get("faultDesc")
        or item.get("description")
        or item.get("name")
        or vo.get("faultName")
        or vo.get("faultDesc")
    )
    reason = _join_text(item.get("reason") or vo.get("reason"))
    solution = _join_text(
        item.get("solveMethod")
        or item.get("solution")
        or vo.get("solveMethod")
        or vo.get("solution")
    )

    entry: dict[str, Any] = {"fault_code": str(code).strip()}
    if description:
        entry["description"] = description
    if reason:
        entry["reason"] = reason
    if solution:
        entry["solution"] = solution
    return entry


def index_fault_codes(raw_codes: Any) -> dict[str, dict[str, Any]]:
    """Build a lookup table mapping normalized fault code strings to details."""
    records: list[dict[str, Any]] = []
    if isinstance(raw_codes, list):
        records = [item for item in raw_codes if isinstance(item, dict)]
    elif isinstance(raw_codes, dict):
        for key, value in raw_codes.items():
            if isinstance(value, dict):
                record = dict(value)
                record.setdefault("faultCode", key)
                records.append(record)
            elif isinstance(value, list):
                records.extend(item for item in value if isinstance(item, dict))

    table: dict[str, dict[str, Any]] = {}
    for record in records:
        entry = _extract_entry(record)
        if entry is None:
            continue
        for lookup_key in _normalize_code_keys(entry["fault_code"]):
            table.setdefault(lookup_key, entry)
    return table


def is_active_fault_code(value: Any) -> bool:
    """Return True when a sensor fault value represents an active fault."""
    if value is None or isinstance(value, bool):
        return False
    if isinstance(value, (int, float)):
        return value not in (0, 255)
    return str(value).strip().lower() not in _NO_FAULT_VALUES


def lookup_fault_info(
    value: Any, fault_table: dict[str, dict[str, Any]]
) -> dict[str, Any] | None:
    """Resolve a raw fault sensor value against the indexed fault table."""
    if not is_active_fault_code(value) or not fault_table:
        return None
    for key in _normalize_code_keys(value):
        if key in fault_table:
            return dict(fault_table[key])
    return None
