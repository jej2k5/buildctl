"""Capture discovery lesson delivery when the operator starts a session."""
from pathlib import Path
from types import SimpleNamespace

from buildctl.supervisor.lesson_delivery import pinned_delivery
from buildctl.supervisor.lesson_scope import project_paths


def discovery_lessons(repo: Path, source: Path, config: dict) -> dict:
    delivery = pinned_delivery(source, config, "discover", SimpleNamespace(allowed_paths=()),
                               lambda: project_paths(repo), scoped=True)
    if delivery.delivered or delivery.omitted or delivery.superseded or delivery.shared_copy:
        return {"text": delivery.text, "receipt": delivery.receipt()}
    return {}
