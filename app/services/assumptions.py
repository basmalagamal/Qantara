"""Assumptions registry: every number in config.json with its label, source and date.

The registry stores the benchmark default. The config file holds the value actually used. If they differ,
the number is shown as YOURS, so a judge can see which numbers a founder replaced.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel

Label = Literal["SOURCED", "DERIVED", "KNOB"]


class AssumptionEntry(BaseModel):
    key: str
    name: str
    default: Any
    low: Any = None
    high: Any = None
    unit: str
    label: Label
    source_name: str
    source_url: str | None = None
    as_of: str
    note: str = ""
    alternatives: dict[str, Any] | None = None


class AssumptionView(AssumptionEntry):
    current: Any
    label_effective: Literal["SOURCED", "DERIVED", "KNOB", "YOURS"]


def load_registry(path: Path) -> list[AssumptionEntry]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    return [AssumptionEntry(**e) for e in raw["assumptions"]]


def get_by_path(raw: dict, key: str) -> Any:
    node: Any = raw
    for part in key.split("."):
        if not isinstance(node, dict) or part not in node:
            raise KeyError(key)
        node = node[part]
    return node


def build_views(registry: list[AssumptionEntry], raw_config: dict) -> list[AssumptionView]:
    views = []
    for entry in registry:
        current = get_by_path(raw_config, entry.key)
        label = "YOURS" if current != entry.default else entry.label
        views.append(AssumptionView(**entry.model_dump(), current=current, label_effective=label))
    return views
