"""Preserve pinned roadmap entries and render the amendment from its record."""
from __future__ import annotations

import copy
import json
import re
from typing import Iterator

from .record import State, record_acceptance
from .specialists import brief_path


def specialist_path(state: State, name: str) -> str:
    return state.base.get("specialists", {}).get(name, {}).get("brief", brief_path(name))


def amendment_config(state: State) -> dict:
    from .render import phase_acceptance, prompt_path

    result = copy.deepcopy(state.base)
    if state.specialists or "specialists" in result:
        result["specialists"] = {name: {**entry, "brief": specialist_path(state, name)}
                                 for name, entry in state.specialists.items()}
    phases = result["phases"]
    defaults = result["phase_defaults"]
    for index, item in enumerate(state.phases):
        number = state.phase_number(index)
        inherited = index < len(state.base["phases"])
        if inherited:
            entry = phases[index]
            prior = record_acceptance(entry)
            requested = item["acceptance"]
            changed = {key for key in prior.keys() | requested.keys() if prior.get(key) != requested.get(key)}
            if changed:
                acceptance = entry.setdefault("acceptance", {})
                for key in changed:
                    acceptance.pop(key, None)
                acceptance.update(phase_acceptance(defaults, number,
                                                   {key: value for key, value in requested.items()
                                                    if key in changed}))
            if item.get("specialists", []) != entry.get("specialists", []):
                entry.pop("specialists", None)
                if item.get("specialists"):
                    entry["specialists"] = item["specialists"]
            entry["name"] = item["name"]
        else:
            entry = {"number": number, "name": item["name"], "prompt": prompt_path(number, item["name"])}
            if acceptance := phase_acceptance(defaults, number, item["acceptance"]):
                entry["acceptance"] = acceptance
            if item.get("specialists"):
                entry["specialists"] = item["specialists"]
            phases.append(entry)
        if inherited and (item["objective"] or item["details"] or item["implements"]
                          or item["acceptance"] != record_acceptance(state.base["phases"][index])):
            entry["prompt"] = f"prompts/phases/amend-{number}-{state.amendment['pin'][:12]}.md"
    return result


def member_spans(text: str, start: int, *, object_members: bool) -> Iterator[tuple[str | None, int, int]]:
    """Find value boundaries in already parsed JSON. The decoder skips nested values and strings."""
    decode = json.JSONDecoder().raw_decode
    pos = start + 1
    while True:
        pos = re.compile(r"[\s,]*").match(text, pos).end()
        if text[pos] in "]}":
            return
        key = None
        if object_members:
            key, pos = decode(text, pos)
            pos = re.compile(r"\s*:\s*").match(text, pos).end()
        _, end = decode(text, pos)
        yield key, pos, end
        pos = end


def roadmap_text(pinned: str, cfg: dict) -> str:
    original = json.loads(pinned)
    changes = []
    for key, start, end in member_spans(pinned, pinned.index("{"), object_members=True):
        if key == "phases":
            spans = list(member_spans(pinned, start, object_members=False))
            for index, (_, left, right) in enumerate(spans):
                after = cfg["phases"][index]
                if after != original["phases"][index]:
                    replacement = json.dumps(after, indent=2, ensure_ascii=False).replace("\n", "\n    ")
                    changes.append((left, right, replacement))
            if appended := cfg["phases"][len(spans):]:
                last = spans[-1][2]
                additions = [
                    json.dumps(entry, indent=2, ensure_ascii=False).replace("\n", "\n    ")
                    for entry in appended
                ]
                changes.append((last, last, ",\n    " + ",\n    ".join(additions)))
        elif original[key] != cfg[key]:
            replacement = json.dumps(cfg[key], indent=2, ensure_ascii=False).replace("\n", "\n  ")
            changes.append((start, end, replacement))
    if "specialists" in cfg and "specialists" not in original:
        end = len(pinned.rstrip()) - 1
        roster = json.dumps(cfg["specialists"], indent=2, ensure_ascii=False).replace("\n", "\n  ")
        start = len(pinned[:end].rstrip())
        changes.append((start, end, f',\n  "specialists": {roster}\n'))
    for start, end, replacement in sorted(changes, reverse=True):
        pinned = pinned[:start] + replacement + pinned[end:]
    return pinned


def amendment_files(state: State, cfg: dict) -> dict[str, bytes]:
    from .render import phase_prompt

    pinned = state.amendment
    files = {"build.yaml": roadmap_text(pinned["roadmap"], cfg).encode()}
    original = state.base["phases"]
    for index, entry in enumerate(cfg["phases"]):
        path = entry["prompt"]
        if index >= len(original):
            files[path] = phase_prompt(state, cfg, index).encode()
        elif path != original[index]["prompt"]:
            previous = pinned["prompts"][original[index]["prompt"]]
            files[path] = (phase_prompt(state, cfg, index)
                           + "\n## Original phase brief\n\n"
                           + "Use the original brief below for context. Follow the amended instructions above.\n\n"
                           + previous).encode()
    for name, entry in state.specialists.items():
        path, brief = specialist_path(state, name), entry["brief"]
        if brief != pinned["briefs"].get(path) and not brief.endswith("\n"):
            brief += "\n"
        files[path] = brief.encode()
    return files
