"""HeyGen must use the Step 3 audio asset, never a text/voice fallback."""
from __future__ import annotations

import json
from pathlib import Path


def test_submit_video_uploads_audio_and_uses_only_audio_asset(monkeypatch, isolated_app_data, tmp_path):
    heygen = isolated_app_data["modules"]["heygenProviderModule"]
    audio = tmp_path / "step3.mp3"
    audio.write_bytes(b"ID3" + b"x" * 2048)
    calls = []

    monkeypatch.setattr(heygen, "_cli_connection", lambda: {"authenticated": True})

    def fake_cli(args, timeout=30):
        calls.append((args, timeout))
        if args[:2] == ["asset", "create"]:
            assert args[-1] == str(audio)
            return {"data": {"asset_id": "asset_step3_voice"}}
        assert args[:2] == ["video", "create"]
        body = json.loads(args[args.index("--data") + 1])
        assert body["audio_asset_id"] == "asset_step3_voice"
        assert body["background"] == {"type": "color", "value": "#0a0a0a"}
        assert "script" not in body
        assert "voice_id" not in body
        return {"data": {"video_id": "video_audio_driven", "video_url": "https://example.test/video.mp4"}}

    monkeypatch.setattr(heygen, "_cli_json", fake_cli)
    result = heygen.submit_video(
        script_text="这段文字只能用于标题，不能驱动口型",
        audio_file=str(audio),
        avatar_id="avatar_1",
        voice_id="must_not_be_used",
        title="音频驱动测试",
    )

    assert result["success"] is True
    assert result["provider_job_id"] == "video_audio_driven"
    assert [args[:2] for args, _ in calls] == [["asset", "create"], ["video", "create"]]


def test_submit_video_rejects_missing_step3_audio(isolated_app_data):
    heygen = isolated_app_data["modules"]["heygenProviderModule"]
    result = heygen.submit_video(avatar_id="avatar_1", audio_file="")
    assert result["success"] is False
    assert "第 3 步" in result["error"]


def test_submit_video_requires_oauth_when_cli_is_not_connected(monkeypatch, isolated_app_data, tmp_path):
    heygen = isolated_app_data["modules"]["heygenProviderModule"]
    audio = tmp_path / "step3.mp3"
    audio.write_bytes(b"ID3" + b"x" * 2048)
    monkeypatch.setattr(heygen, "_cli_connection", lambda: None)
    result = heygen.submit_video(audio_file=str(audio), avatar_id="avatar_1", aspect_ratio="9:16")

    assert result["success"] is False
    assert "auth login" in result["error"]


def test_queue_passes_step3_audio_to_heygen(monkeypatch, isolated_app_data):
    queue = isolated_app_data["modules"]["apiQueueModule"]
    captured = {}

    class Provider:
        @staticmethod
        def generate_digital_human_job(*args, **kwargs):
            captured.update(kwargs)
            captured["script_text"] = args[0] if args else ""
            return {"success": True, "output_file": "/tmp/output.mp4"}

    monkeypatch.setattr(queue.importlib, "import_module", lambda name: Provider)
    result = queue._do_dispatch(
        "digital_human_heygen", "heygen",
        {"audio_file": "/tmp/step3.mp3", "avatar_id": "avatar_1", "script_text": "text"},
    )
    assert result["success"] is True
    assert captured["audio_file"] == "/tmp/step3.mp3"
