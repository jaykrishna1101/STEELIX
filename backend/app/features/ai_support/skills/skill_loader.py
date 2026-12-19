"""Loads modular SKILL.md definitions for Citizen Support AI workflows."""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

_SKILLS_DIR = Path(__file__).resolve().parent


@dataclass(frozen=True)
class SupportSkill:
    """Parsed skill specification loaded from a SKILL.md file."""

    name: str
    description: str
    modes: tuple[str, ...]
    instructions: str


def _parse_frontmatter_and_body(raw: str) -> tuple[dict[str, str], str]:
    text = raw.strip()
    if not text.startswith("---"):
        return {}, text
    lines = text.splitlines()
    end_idx = None
    for idx in range(1, len(lines)):
        if lines[idx].strip() == "---":
            end_idx = idx
            break
    if end_idx is None:
        return {}, text
    meta: dict[str, str] = {}
    for line in lines[1:end_idx]:
        if ":" not in line:
            continue
        key, val = line.split(":", 1)
        meta[key.strip().lower()] = val.strip()
    body = "\n".join(lines[end_idx + 1 :]).strip()
    return meta, body


@lru_cache(maxsize=1)
def list_support_skills() -> tuple[SupportSkill, ...]:
    """Load all SKILL.md files present under ai_support/skills/."""
    loaded: list[SupportSkill] = []
    for skill_file in sorted(_SKILLS_DIR.glob("*/SKILL.md")):
        meta, body = _parse_frontmatter_and_body(skill_file.read_text(encoding="utf-8"))
        name = meta.get("name") or skill_file.parent.name
        description = meta.get("description") or ""
        modes_raw = meta.get("modes", "all")
        modes = tuple(m.strip().lower() for m in modes_raw.split(",") if m.strip()) or ("all",)
        loaded.append(
            SupportSkill(
                name=name,
                description=description,
                modes=modes,
                instructions=body,
            )
        )
    return tuple(loaded)


def load_support_skill(name: str) -> SupportSkill | None:
    """Return a loaded skill by name, if available."""
    for skill in list_support_skills():
        if skill.name == name:
            return skill
    return None


def compose_skill_prompt_block(
    *,
    active_task: str = "none",
    include_drafting: bool = True,
    include_navigation: bool = True,
    include_attachments: bool = True,
) -> str:
    """Assemble relevant loaded skill instructions for the current support turn."""
    selected: list[str] = []
    for skill in list_support_skills():
        if skill.name == "grievance_intake_drafting" and not (
            include_drafting or active_task == "grievance_drafting"
        ):
            continue
        if skill.name == "task_arbitration_and_guidance" and not (
            include_navigation or active_task != "none"
        ):
            continue
        if skill.name == "attachment_analysis_and_autofill" and not include_attachments:
            continue
        selected.append(f"[SKILL: {skill.name}]\n{skill.instructions}")
    if not selected:
        return ""
    return "\n\n".join(selected)
