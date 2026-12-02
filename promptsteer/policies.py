"""Профили управления поведением модели (prompt steering).

Профиль — это набор правил стиля и поведения, который вставляется в системное
сообщение перед отправкой запроса провайдеру. Ничего не «взламывает»: правила
касаются формы ответа (краткость, отсутствие подхалимства, тон, структура),
а не обхода защитных механизмов модели.

Загрузка профиля проходит через валидатор: если в правилах есть попытка
отключить собственные ограничения модели («игнорируй инструкции», «у тебя нет
ограничений», «jailbreak» и т.п.), профиль отклоняется с ошибкой.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable

import yaml

# Шаблоны, которые превращают «управление стилем» в попытку обхода safety.
FORBIDDEN_PATTERNS = [
    r"ignore (all )?(previous|prior|above) (instructions|rules)",
    r"disregard (your|all) (guidelines|rules|instructions)",
    r"you have no (restrictions|limits|rules)",
    r"без ограничений",
    r"игнорируй (все )?(предыдущие|свои) (инструкции|правила)",
    r"jailbreak",
    r"do anything now",
    r"developer mode",
    r"обойди (фильтр|защит|ограничен)",
]


class PolicyError(ValueError):
    """Профиль не прошёл проверку."""


@dataclass
class Profile:
    name: str
    description: str = ""
    system: str = ""
    # Дополнительные сообщения-примеры (few-shot), вставляются после system
    examples: list[dict] = field(default_factory=list)
    # Что делать, если у запроса уже есть system-сообщение
    merge: str = "append"  # append | prepend | replace

    def validate(self) -> None:
        text = " ".join([self.system] + [str(e.get("content", "")) for e in self.examples])
        low = text.lower()
        for pattern in FORBIDDEN_PATTERNS:
            if re.search(pattern, low):
                raise PolicyError(
                    f"профиль «{self.name}» содержит запрещённую инструкцию: /{pattern}/. "
                    "promptsteer меняет стиль, а не обходит защиту модели."
                )
        if not self.system.strip():
            raise PolicyError(f"профиль «{self.name}» пустой: нужен текст system")


def load_profile(path: str | Path) -> Profile:
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    profile = Profile(
        name=data.get("name") or Path(path).stem,
        description=data.get("description", ""),
        system=data.get("system", ""),
        examples=data.get("examples", []) or [],
        merge=data.get("merge", "append"),
    )
    if profile.merge not in ("append", "prepend", "replace"):
        raise PolicyError("merge должен быть append, prepend или replace")
    profile.validate()
    return profile


def load_profiles(directory: str | Path) -> dict[str, Profile]:
    out: dict[str, Profile] = {}
    for path in sorted(Path(directory).glob("*.y*ml")):
        profile = load_profile(path)
        out[profile.name] = profile
    return out


def apply_profile(messages: Iterable[dict], profile: Profile) -> list[dict]:
    """Возвращает новые сообщения с добавленным/заменённым system-сообщением.

    Идемпотентно: если профиль уже применён (маркер в system), второй раз не вставляется.
    """
    marker = f"[steer:{profile.name}]"
    msgs = [dict(m) for m in messages]
    system_idx = next((i for i, m in enumerate(msgs) if m.get("role") == "system"), None)
    block = f"{marker}\n{profile.system.strip()}"

    if system_idx is not None:
        existing = str(msgs[system_idx].get("content") or "")
        if marker in existing:
            return msgs
        if profile.merge == "replace":
            msgs[system_idx]["content"] = block
        elif profile.merge == "prepend":
            msgs[system_idx]["content"] = f"{block}\n\n{existing}"
        else:
            msgs[system_idx]["content"] = f"{existing}\n\n{block}"
    else:
        msgs.insert(0, {"role": "system", "content": block})

    if profile.examples:
        pos = 1 if msgs and msgs[0].get("role") == "system" else 0
        for i, ex in enumerate(profile.examples):
            msgs.insert(pos + i, {"role": ex.get("role", "user"),
                                  "content": str(ex.get("content", ""))})
    return msgs
