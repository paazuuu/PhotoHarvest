import json
import threading
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from conftest import raw, verdict
from snapharvest import vlm


@pytest.fixture
def server(cfg):
    replies, seen = [], []

    class H(BaseHTTPRequestHandler):
        def do_POST(self):
            seen.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            status, content, finish = replies.pop(0)
            self.send_response(status)
            self.end_headers()
            self.wfile.write(json.dumps({"choices": [
                {"message": {"content": content}, "finish_reason": finish}]}).encode())

        def do_GET(self):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'{"data":[{"id":"m1"}]}')

        def log_message(self, *a):
            pass

    s = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield replace(cfg, base_url=f"http://127.0.0.1:{s.server_port}/v1"), replies, seen
    s.shutdown()
    s.server_close()


def test_success_ignores_proxy(server, monkeypatch):
    monkeypatch.setenv("http_proxy", "http://127.0.0.1:1")
    cfg, replies, seen = server
    replies.append((200, raw(verdict()), "stop"))
    assert vlm.classify(b"jpeg", cfg).destination == "research"
    assert seen[0]["response_format"]["type"] == "json_schema"
    assert seen[0]["messages"][1]["content"][1]["image_url"]["url"] == "data:image/jpeg;base64,anBlZw=="
    assert vlm.list_models(cfg) == ["m1"]


def test_retries_then_succeeds(server):
    cfg, replies, seen = server
    replies += [(500, "", "stop"), (200, "{壊れ", "stop"), (200, raw(verdict()), "stop")]
    vlm.classify(b"x", cfg)
    assert [s["temperature"] for s in seen] == [0, 0.2, 0.4]
    assert [s["frequency_penalty"] for s in seen] == [0, 0.5, 1.0]


def test_gives_up_after_two_retries(server):
    cfg, replies, seen = server
    replies += [(200, raw(verdict()), "length")] * 3
    with pytest.raises(vlm.VLMError):
        vlm.classify(b"x", cfg)
    assert len(seen) == 3


def test_missing_model_and_dead_server_stop_immediately(server, cfg):
    live, replies, seen = server
    replies.append((404, "", "stop"))
    with pytest.raises(vlm.VLMUnavailable):
        vlm.classify(b"x", live)
    assert len(seen) == 1
    with pytest.raises(vlm.VLMUnavailable):
        vlm.classify(b"x", replace(cfg, base_url="http://127.0.0.1:1/v1"))


def test_prompt_explains_fields(cfg):
    p = vlm.prompt(replace(cfg, fields=("Backend_Infra", "Robotics", "Other")))
    assert "- Backend_Infra: サーバー側" in p and "\n- Robotics\n" in p and "AI_ML" not in p
