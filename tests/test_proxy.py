import json

import httpx
import pytest
from fastapi.testclient import TestClient

from wordtamer import proxy


class AsyncChunks(httpx.AsyncByteStream):
    def __init__(self, chunks):
        self._chunks = chunks

    async def __aiter__(self):
        for c in self._chunks:
            yield c


@pytest.fixture()
def client(monkeypatch):
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        seen["body"] = body
        if body.get("stream"):
            return httpx.Response(200, stream=AsyncChunks([b'data: {"ok":true}\n\n', b"data: [DONE]\n\n"]),
                                  headers={"content-type": "text/event-stream"})
        return httpx.Response(200, json={"choices": [{"index": 0, "message": {
            "role": "assistant", "content": "ok"}}]})

    transport = httpx.MockTransport(handler)
    real = httpx.AsyncClient

    def fake(*a, **kw):
        kw.pop("timeout", None)
        return real(transport=transport)

    monkeypatch.setattr(proxy.httpx, "AsyncClient", fake)
    with TestClient(proxy.app) as c:
        c.seen = seen
        yield c


def test_healthz_lists_profiles(client):
    data = client.get("/healthz").json()
    assert data["status"] == "ok"
    assert "concise" in data["profiles"]


def test_preview_applies_profile(client):
    r = client.post("/v1/preview", json={"messages": [{"role": "user", "content": "x"}]},
                    headers={"X-Wordtamer-Profile": "concise"})
    assert r.status_code == 200
    assert "[steer:concise]" in r.json()["messages"][0]["content"]


def test_unknown_profile_returns_404(client):
    r = client.post("/v1/preview", json={"messages": []},
                    headers={"X-Wordtamer-Profile": "no-such-profile"})
    assert r.status_code == 404


def test_chat_injects_system_before_upstream(client):
    r = client.post("/v1/chat/completions",
                    json={"model": "m", "messages": [{"role": "user", "content": "вопрос"}]},
                    headers={"X-Wordtamer-Profile": "direct", "Authorization": "Bearer test"})
    assert r.status_code == 200
    assert r.headers["X-Wordtamer-Profile"] == "direct"
    sent = client.seen["body"]["messages"]
    assert sent[0]["role"] == "system" and "[steer:direct]" in sent[0]["content"]


def test_stream_passthrough(client):
    with client.stream("POST", "/v1/chat/completions",
                       json={"model": "m", "stream": True,
                             "messages": [{"role": "user", "content": "x"}]},
                       headers={"X-Wordtamer-Profile": "default"}) as r:
        body = "".join(r.iter_text())
    assert "[DONE]" in body
