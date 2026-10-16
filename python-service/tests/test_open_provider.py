"""开放模型协议的本地契约测试，不连接真实 GPU 或第三方服务。"""
from __future__ import annotations


def test_open_profile_masks_secret_and_lists_voice_entry(isolated_app_data):
    provider = isolated_app_data["modules"]["openProviderModule"]
    saved = provider.save_profile(
        kind="voice", name="本机声音", base_url="http://127.0.0.1:18180",
        api_key="top-secret-token", model_id="voice_default",
    )
    assert saved["api_key"] == ""
    assert "secret" not in saved["api_key_masked"]
    assert provider.list_voice_entries() == [{
        "id": f"open_voice:{saved['id']}", "name": "本机声音", "type": "open_api",
        "provider": "open", "remote_voice_id": "voice_default",
    }]


def test_open_llm_uses_full_endpoint_and_parses_openai_response(monkeypatch, isolated_app_data):
    provider = isolated_app_data["modules"]["openProviderModule"]
    saved = provider.save_profile(
        kind="llm", name="局域网 Qwen",
        base_url="http://192.168.1.20:8000/v1/chat/completions",
        api_key="secret-token", model_id="Qwen2.5-7B-Instruct",
    )
    assert saved["api_key"] == ""
    captured = {}

    class Response:
        def raise_for_status(self): pass
        def json(self):
            return {"choices": [{"message": {"content": "这是改写后的口播稿"}}]}

    def post(url, **kwargs):
        captured["url"] = url
        captured.update(kwargs)
        return Response()

    monkeypatch.setattr(provider.requests, "post", post)
    result = provider.generate_text(saved["id"], "请改写这段文案", system="只输出正文")
    assert result["text"] == "这是改写后的口播稿"
    assert captured["url"] == "http://192.168.1.20:8000/v1/chat/completions"
    assert captured["headers"]["Authorization"] == "Bearer secret-token"
    assert captured["json"]["model"] == "Qwen2.5-7B-Instruct"


def test_open_voice_synthesize_writes_binary_audio(monkeypatch, isolated_app_data, tmp_path):
    provider = isolated_app_data["modules"]["openProviderModule"]
    saved = provider.save_profile("voice", "本机声音", "http://127.0.0.1:18180", model_id="voice_1")

    class Response:
        headers = {"content-type": "audio/mpeg"}
        content = b"ID3test"
        def raise_for_status(self): pass

    monkeypatch.setattr(provider.requests, "post", lambda *args, **kwargs: Response())
    output = tmp_path / "speech.mp3"
    result = provider.synthesize(saved["id"], "", "你好", str(output))
    assert result["success"] is True
    assert output.read_bytes() == b"ID3test"


def test_open_voice_clone_sets_profile_default_voice(monkeypatch, isolated_app_data, tmp_path):
    provider = isolated_app_data["modules"]["openProviderModule"]
    saved = provider.save_profile("voice", "本机声音", "http://127.0.0.1:18180")
    source = tmp_path / "reference.wav"
    source.write_bytes(b"RIFFtest")

    class Response:
        def raise_for_status(self): pass
        def json(self): return {"voice_id": "voice_cloned"}

    monkeypatch.setattr(provider.requests, "post", lambda *args, **kwargs: Response())
    result = provider.clone_voice(saved["id"], str(source), "我的声音")
    assert result["voice_id"].endswith(":voice_cloned")
    entry = provider.list_voice_entries()[0]
    assert entry["remote_voice_id"] == "voice_cloned"


def test_queue_dispatches_open_avatar_with_step3_audio(monkeypatch, isolated_app_data):
    queue = isolated_app_data["modules"]["apiQueueModule"]
    captured = {}

    class Provider:
        @staticmethod
        def generate_digital_human_job(**kwargs):
            captured.update(kwargs)
            return {"success": True, "output_file": "/tmp/open.mp4"}

    monkeypatch.setattr(queue.importlib, "import_module", lambda name: Provider)
    result = queue._do_dispatch("digital_human_open", "open_avatar", {
        "open_profile_id": "open_avatar_1", "audio_file": "/tmp/step3.mp3", "output_dir": "/tmp/out",
    })
    assert result["output_file"] == "/tmp/open.mp4"
    assert captured["profile_id"] == "open_avatar_1"
    assert captured["audio_file"] == "/tmp/step3.mp3"
