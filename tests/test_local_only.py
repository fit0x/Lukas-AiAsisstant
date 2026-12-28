"""Local Only mode: nothing leaves the PC, loopback still works, online tools are off."""
import asyncio
import socket

import pytest

from core import local_only


@pytest.fixture
def offline():
    local_only.install()
    local_only._apply(True)
    yield
    local_only._apply(False)


def echo_server():
    server = socket.socket()
    server.bind(("127.0.0.1", 0))
    server.listen()
    return server


def test_outside_is_refused_and_this_pc_is_not(offline):
    for family, kind, address in ((socket.AF_INET, socket.SOCK_STREAM, ("93.184.216.34", 80)),
                                  (socket.AF_INET, socket.SOCK_DGRAM, ("8.8.8.8", 53))):
        with socket.socket(family, kind) as s, pytest.raises(local_only.LocalOnlyError):
            s.sendto(b"x", address) if kind == socket.SOCK_DGRAM else s.connect(address)
    with pytest.raises(local_only.LocalOnlyError):
        socket.getaddrinfo("example.com", 443)
    with echo_server() as server:
        socket.create_connection(server.getsockname(), timeout=2).close()


def test_async_connections_are_refused_too(offline):
    async def go(host, port):
        _r, w = await asyncio.wait_for(asyncio.open_connection(host, port), 3)
        w.close()

    with pytest.raises(local_only.LocalOnlyError):          # an address: no name lookup to catch it
        asyncio.run(go("93.184.216.34", 80))
    with echo_server() as server:
        asyncio.run(go(*server.getsockname()))


def test_a_connection_opened_before_the_switch_cannot_send(monkeypatch):
    local_only.install()
    with echo_server() as server:
        client = socket.create_connection(server.getsockname(), timeout=2)
        monkeypatch.setattr(local_only, "is_loopback", lambda host: False)     # pretend it was far away
        local_only._apply(True)
        try:
            with pytest.raises(local_only.LocalOnlyError):
                client.sendall(b"hello")
        finally:
            local_only._apply(False)
            client.close()


def test_only_listed_tools_run_and_cloud_models_are_not_local(offline, monkeypatch):
    assert local_only.refusal("web_search") and local_only.refusal("some_new_tool") and local_only.refusal("mcp_tools")
    assert local_only.refusal("open_app") is None
    local_only._apply(False)
    assert local_only.refusal("web_search") is None
    monkeypatch.setattr(local_only, "ollama_models", lambda: ["qwen3.5:2b"])
    cfg = local_only.provider_config("openai_compat@ollama",
                                     {"base_url": "https://api.example.com/v1", "api_key": "k", "model": "gpt-x"})
    assert cfg["base_url"].startswith("http://127.0.0.1") and cfg["api_key"] == "" and cfg["model"] == "qwen3.5:2b"


def test_the_real_list_of_local_models_leaves_out_cloud_ones(monkeypatch):
    import io
    import json
    import urllib.request

    reply = {"models": [{"name": "qwen3.5:2b"}, {"name": "nomic-embed-text:latest"}, {"name": "gpt-oss:120b-cloud"},
                        {"name": "glm:cloud"}, {"name": "big", "remote_host": "https://ollama.com"}]}

    class Opener:
        def open(self, *a, **k):
            return io.BytesIO(json.dumps(reply).encode())

    monkeypatch.setattr(urllib.request, "build_opener", lambda *a: Opener())
    assert local_only.ollama_models() == ["qwen3.5:2b"]


def test_switching_needs_everything_on_this_pc(monkeypatch):
    from actions import privacy_mode as pm

    switched = []
    monkeypatch.setattr(local_only, "set_on", switched.append)
    monkeypatch.setattr(local_only, "ollama_models", lambda: ["qwen3.5:2b"])
    monkeypatch.setattr(local_only, "speech_model_here", lambda: False)
    assert "speech model" in pm.privacy_mode({"action": "local"}) and not switched
    monkeypatch.setattr(local_only, "speech_model_here", lambda: True)
    pm.privacy_mode({"action": "local"})
    assert switched == [True]
    assert local_only.provider_config("whisper@local", {"backend": "api", "base_url": "https://x"})["base_url"] == ""
