"""OpenAI-совместимый прокси, который применяет профиль поведения к запросу.

Клиент меняет base_url на http://127.0.0.1:8788/v1 и указывает профиль заголовком
X-Wordtamer-Profile (или оставляет профиль по умолчанию). Прокси вставляет правила
в system-сообщение и передаёт запрос провайдеру. Ответ не изменяется.
"""
from __future__ import annotations

import os
from typing import Any

import httpx
from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import JSONResponse, StreamingResponse

from .policies import PolicyError, Profile, apply_profile, load_profiles

UPSTREAM = os.environ.get("WORDTAMER_UPSTREAM", "https://api.openai.com/v1").rstrip("/")
PROFILE_DIR = os.environ.get("WORDTAMER_PROFILE_DIR",
                             os.path.join(os.path.dirname(__file__), "..", "profiles"))
DEFAULT_PROFILE = os.environ.get("WORDTAMER_DEFAULT_PROFILE", "default")
TIMEOUT = float(os.environ.get("WORDTAMER_TIMEOUT", "120"))

_profiles: dict[str, Profile] = {}
try:
    _profiles = load_profiles(PROFILE_DIR)
except Exception:  # каталог может отсутствовать при установке из пакета
    _profiles = {}

app = FastAPI(title="Wordtamer", version="0.1.0",
              description="Prompt steering proxy: поведение модели задаётся профилями")


def profiles() -> dict[str, Profile]:
    return _profiles


@app.post("/admin/reload")
async def reload_profiles() -> dict:
    global _profiles
    _profiles = load_profiles(PROFILE_DIR)
    return {"loaded": sorted(_profiles)}


@app.get("/v1/profiles")
async def list_profiles() -> dict:
    return {"default": DEFAULT_PROFILE,
            "profiles": [{"name": p.name, "description": p.description,
                          "chars": len(p.system), "merge": p.merge}
                         for p in _profiles.values()]}


@app.get("/healthz")
async def healthz() -> dict:
    return {"status": "ok", "upstream": UPSTREAM,
            "profiles": sorted(_profiles), "default": DEFAULT_PROFILE}


def _pick(name: str | None) -> Profile:
    if not name:
        name = DEFAULT_PROFILE
    profile = _profiles.get(name)
    if profile is None:
        raise HTTPException(status_code=404,
                            detail=f"нет профиля «{name}»; доступны: {sorted(_profiles)}")
    return profile


@app.post("/v1/preview")
async def preview(request: Request, x_wordtamer_profile: str | None = Header(default=None)) -> dict:
    """Показать, как будет выглядеть запрос после применения профиля."""
    body = await request.json()
    profile = _pick(x_wordtamer_profile or body.get("profile"))
    messages = apply_profile(body.get("messages", []), profile)
    return {"profile": profile.name, "messages": messages}


@app.post("/v1/chat/completions")
async def chat(request: Request, authorization: str | None = Header(default=None),
               x_wordtamer_profile: str | None = Header(default=None)):
    body: dict[str, Any] = await request.json()
    profile = _pick(x_wordtamer_profile or body.pop("wordtamer_profile", None))
    body["messages"] = apply_profile(body.get("messages", []), profile)

    headers = {"Content-Type": "application/json"}
    if authorization:
        headers["Authorization"] = authorization
    elif os.environ.get("WORDTAMER_UPSTREAM_KEY"):
        headers["Authorization"] = f"Bearer {os.environ['WORDTAMER_UPSTREAM_KEY']}"

    if body.get("stream"):
        async def gen():
            async with httpx.AsyncClient(timeout=TIMEOUT) as client:
                async with client.stream("POST", f"{UPSTREAM}/chat/completions",
                                         json=body, headers=headers) as r:
                    async for chunk in r.aiter_raw():
                        yield chunk
        return StreamingResponse(gen(), media_type="text/event-stream",
                                 headers={"X-Wordtamer-Profile": profile.name})

    async with httpx.AsyncClient(timeout=TIMEOUT) as client:
        r = await client.post(f"{UPSTREAM}/chat/completions", json=body, headers=headers)
    resp = JSONResponse(r.json() if r.content else {}, status_code=r.status_code)
    resp.headers["X-Wordtamer-Profile"] = profile.name
    return resp


@app.get("/v1/models")
async def models(authorization: str | None = Header(default=None)):
    async with httpx.AsyncClient(timeout=TIMEOUT) as client:
        r = await client.get(f"{UPSTREAM}/models", headers={"Authorization": authorization or ""})
    return JSONResponse(r.json(), status_code=r.status_code)
