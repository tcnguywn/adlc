"""Filesystem Skill Loader for custom AI-DLC agent skills (`SKILL.md` + `references/*`)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from aidlc.contracts.enums import AgentId
from aidlc.core.config import PlatformSettings

_FRONTMATTER_RE = re.compile(r"\A---\s*\r?\n(.*?)\r?\n---\s*(?:\r?\n|\Z)", re.DOTALL)


@dataclass(frozen=True)
class SkillMetadata:
    """Parsed metadata and filesystem locations for one discovered skill."""

    name: str
    description: str
    when_to_use: str
    root_dir: Path
    skill_file: Path
    references: tuple[str, ...]

    def to_summary_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "when_to_use": self.when_to_use,
            "references": list(self.references),
        }


def _parse_skill_frontmatter(skill_file: Path) -> tuple[str, str, str]:
    text = skill_file.read_text(encoding="utf-8", errors="replace")
    match = _FRONTMATTER_RE.match(text)
    name = skill_file.parent.name
    description = ""
    when_to_use = ""
    if match:
        try:
            parsed = yaml.safe_load(match.group(1))
        except yaml.YAMLError:
            parsed = None
        if isinstance(parsed, dict):
            raw_name = str(parsed.get("name") or "").strip()
            if raw_name:
                name = raw_name
            description = " ".join(str(parsed.get("description") or "").split())
            when_to_use = " ".join(str(parsed.get("whenToUse") or parsed.get("when_to_use") or "").split())
    return name, description, when_to_use


def _discover_references(skill_dir: Path) -> tuple[str, ...]:
    refs: list[str] = []
    for path in sorted(skill_dir.rglob("*.md")):
        if path.name.lower() == "skill.md" and path.parent == skill_dir:
            continue
        if path.is_file():
            refs.append(path.relative_to(skill_dir).as_posix())
    return tuple(refs)


class SkillCatalog:
    """In-process skill registry enabling lazy loading of `SKILL.md` and `references/*.md`."""

    def __init__(self, skills: dict[str, SkillMetadata]) -> None:
        self._skills = skills

    @classmethod
    def load_for_agent(cls, settings: PlatformSettings, agent_id: AgentId) -> SkillCatalog:
        if not settings.skills_enabled:
            return cls({})

        excluded = {name.strip().lower() for name in settings.get_excluded_skills() if name.strip()}
        discovered: dict[str, SkillMetadata] = {}

        for base_dir in settings.resolve_skill_dirs(agent_id):
            if not base_dir.is_dir():
                continue
            for entry in sorted(base_dir.iterdir()):
                if not entry.is_dir():
                    continue
                skill_file = entry / "SKILL.md"
                if not skill_file.is_file():
                    continue
                name, description, when_to_use = _parse_skill_frontmatter(skill_file)
                key = name.lower()
                if key in excluded or key in discovered:
                    continue
                refs = _discover_references(entry)
                discovered[key] = SkillMetadata(
                    name=name,
                    description=description,
                    when_to_use=when_to_use,
                    root_dir=entry.resolve(),
                    skill_file=skill_file.resolve(),
                    references=refs,
                )

        return cls(discovered)

    @property
    def skills(self) -> tuple[SkillMetadata, ...]:
        return tuple(self._skills.values())

    def __len__(self) -> int:
        return len(self._skills)

    def get(self, name: str) -> SkillMetadata | None:
        return self._skills.get(name.strip().lower())

    def list_skills(self) -> list[dict[str, Any]]:
        return [skill.to_summary_dict() for skill in self._skills.values()]

    def read_skill(self, skill_name: str, reference_path: str | None = None) -> str:
        meta = self.get(skill_name)
        if meta is None:
            available = ", ".join(s.name for s in self._skills.values()) or "(none)"
            raise KeyError(f"Unknown skill '{skill_name}'. Available skills: {available}")

        if not reference_path or not reference_path.strip():
            return meta.skill_file.read_text(encoding="utf-8", errors="replace")

        cleaned = reference_path.strip().replace("\\", "/").lstrip("/")
        candidate = (meta.root_dir / cleaned).resolve()
        if candidate != meta.root_dir and meta.root_dir not in candidate.parents:
            raise ValueError(f"Path traversal rejected for skill reference: {reference_path!r}")
        if not candidate.is_file():
            avail_refs = ", ".join(meta.references) or "(none)"
            raise FileNotFoundError(
                f"Reference '{reference_path}' not found in skill '{meta.name}'. Available: {avail_refs}"
            )
        return candidate.read_text(encoding="utf-8", errors="replace")

    def render_catalog_prompt(self) -> str:
        if not self._skills:
            return ""
        lines: list[str] = [
            "## Available Specialist Skills (Lazy-Loadable via `read_skill`)",
            (
                "You have access to curated specialist skills and domain reference playbooks. "
                "Call `read_skill(skill_name=...)` to load a skill's `SKILL.md` instructions, and "
                "`read_skill(skill_name=..., reference_path='references/<file>.md')` to load "
                "domain-specific guidance before finalizing your analysis or artifacts."
            ),
            "",
        ]
        for meta in self._skills.values():
            lines.append(f"- **`{meta.name}`**: {meta.description}")
            if meta.when_to_use:
                lines.append(f"  - *When to use*: {meta.when_to_use}")
            if meta.references:
                refs_preview = ", ".join(f"`{r}`" for r in meta.references)
                lines.append(f"  - *References*: {refs_preview}")
        return "\n".join(lines)
