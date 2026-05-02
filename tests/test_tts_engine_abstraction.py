from __future__ import annotations

import base64
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import wave

from qwen_tts_podcast.audio import is_readable_wav
from qwen_tts_podcast.cli import _prepare_audio_parts
from qwen_tts_podcast.config import build_settings
from qwen_tts_podcast.providers.base import SynthesisRequest
from qwen_tts_podcast.providers.cosyvoice import CosyVoiceOptions, CosyVoiceRestProvider
from qwen_tts_podcast.providers.qwen import QwenConversationProvider, QwenSynthesizerOptions
from qwen_tts_podcast.script_parser import ScriptSegment
from qwen_tts_podcast.state import SegmentState, load_state
from qwen_tts_podcast_seperation.blocks import ScriptBlock
from qwen_tts_podcast_seperation.slide_merge import build_slide_plans


class TTSConfigTests(unittest.TestCase):
    def test_default_engine_is_qwen(self) -> None:
        settings = build_settings({}, {})

        self.assertEqual(settings.engine, "qwen")
        self.assertEqual(settings.model, "qwen3-tts-instruct-flash")
        self.assertEqual(settings.sample_rate, 24000)

    def test_cosyvoice_requires_explicit_engine(self) -> None:
        with self.assertRaisesRegex(ValueError, "explicit engine=cosyvoice"):
            build_settings({"model": "cosyvoice-v3-flash"}, {})

    def test_cosyvoice_settings_accept_legacy_voice_aliases(self) -> None:
        settings = build_settings(
            {
                "engine": "cosyvoice",
                "model": "cosyvoice-v3-flash",
                "host_voice": "longanyang",
                "guest_voice": "longanhuan",
                "sample_rate": "24000",
            },
            {},
        )

        self.assertEqual(settings.engine, "cosyvoice")
        self.assertEqual(settings.host_voice, "longanyang")
        self.assertEqual(settings.guest_voice, "longanhuan")

    def test_cosyvoice_v35_rejects_known_system_voices(self) -> None:
        with self.assertRaisesRegex(ValueError, "do not support system voices"):
            build_settings(
                {
                    "engine": "cosyvoice",
                    "model": "cosyvoice-v3.5-plus",
                    "host_voice": "longanyang",
                    "guest_voice": "longanhuan",
                },
                {},
            )


class TTSProviderTests(unittest.TestCase):
    def test_qwen_provider_keeps_dashscope_request_shape(self) -> None:
        dashscope = SimpleNamespace(MultiModalConversation=SimpleNamespace(call=lambda **_: None))
        with patch.dict(sys.modules, {"dashscope": dashscope}):
            provider = QwenConversationProvider(
                QwenSynthesizerOptions(
                    api_key="test-key",
                    base_url="https://dashscope.aliyuncs.com/api/v1",
                    model="qwen3-tts-flash",
                    language_type="Chinese",
                    instructions="calm",
                    optimize_instructions=True,
                    request_timeout=12.0,
                )
            )

        kwargs = provider._build_dashscope_call_kwargs("你好", "Chelsie")

        self.assertEqual(kwargs["model"], "qwen3-tts-flash")
        self.assertEqual(kwargs["text"], "你好")
        self.assertEqual(kwargs["voice"], "Chelsie")
        self.assertEqual(kwargs["language_type"], "Chinese")
        self.assertEqual(kwargs["instructions"], "calm")
        self.assertTrue(kwargs["optimize_instructions"])
        self.assertFalse(kwargs["stream"])
        self.assertEqual(kwargs["timeout"], 12.0)

    def test_cosyvoice_provider_posts_wav_request_and_downloads_url(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            output_file = Path(temp_dir) / "segment.wav"
            post_response = _JsonResponse(
                200,
                {
                    "output": {
                        "audio": {
                            "url": "https://example.test/audio.wav",
                        }
                    }
                },
            )
            get_response = _BytesResponse(_tiny_wav_bytes())
            provider = CosyVoiceRestProvider(
                CosyVoiceOptions(
                    api_key="test-key",
                    base_url="https://dashscope.aliyuncs.com/api/v1",
                    model="cosyvoice-v3-flash",
                    sample_rate=24000,
                    request_timeout=9.0,
                    max_retries=0,
                )
            )

            with patch("requests.post", return_value=post_response) as post, patch(
                "requests.get", return_value=get_response
            ) as get:
                provider.synthesize_to_wav(
                    SynthesisRequest(
                        text="你好",
                        voice_ref="longanyang",
                        style_instruction="自然讲述",
                        sample_rate=24000,
                    ),
                    output_file,
                )

            self.assertTrue(is_readable_wav(output_file))
        post.assert_called_once()
        post_kwargs = post.call_args.kwargs
        self.assertEqual(
            post.call_args.args[0],
            "https://dashscope.aliyuncs.com/api/v1/services/audio/tts/SpeechSynthesizer",
        )
        self.assertEqual(post_kwargs["json"]["model"], "cosyvoice-v3-flash")
        self.assertEqual(post_kwargs["json"]["input"]["voice"], "longanyang")
        self.assertEqual(post_kwargs["json"]["input"]["format"], "wav")
        self.assertEqual(post_kwargs["json"]["input"]["sample_rate"], 24000)
        self.assertEqual(post_kwargs["json"]["input"]["instruction"], "自然讲述")
        get.assert_called_once_with("https://example.test/audio.wav", stream=True, timeout=9.0)

    def test_cosyvoice_provider_wraps_base64_pcm_data_as_wav(self) -> None:
        pcm = b"\x00\x00" * 32
        with tempfile.TemporaryDirectory() as temp_dir:
            output_file = Path(temp_dir) / "segment.wav"
            provider = CosyVoiceRestProvider(
                CosyVoiceOptions(
                    api_key="test-key",
                    base_url="https://dashscope.aliyuncs.com/api/v1",
                    model="cosyvoice-v3-flash",
                    sample_rate=24000,
                    max_retries=0,
                )
            )
            with patch(
                "requests.post",
                return_value=_JsonResponse(
                    200,
                    {"output": {"audio": {"data": base64.b64encode(pcm).decode("ascii")}}},
                ),
            ):
                provider.synthesize_to_wav(
                    SynthesisRequest(text="你好", voice_ref="longanyang", sample_rate=24000),
                    output_file,
                )

            self.assertTrue(is_readable_wav(output_file))


class TTSPipelineTests(unittest.TestCase):
    def test_prepare_audio_parts_writes_state_and_invalidates_changed_fingerprint(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            state_file = root / "state.json"
            segment = ScriptSegment(
                index=1,
                role="主持人",
                text="你好",
                voice="Chelsie",
                source_line=1,
            )
            settings = build_settings({"api_key": "test-key"}, {})
            engine = _FakeEngine()

            _prepare_audio_parts([segment], root, state_file, {}, settings, synthesizer=engine)
            state = load_state(state_file)
            self.assertEqual(engine.calls, 1)
            self.assertIsNotNone(state[1].fingerprint)

            _prepare_audio_parts([segment], root, state_file, state, settings, synthesizer=engine)
            self.assertEqual(engine.calls, 1)

            changed_settings = build_settings({"api_key": "test-key", "model": "qwen3-tts-plus"}, {})
            changed_engine = _FakeEngine()
            _prepare_audio_parts(
                [segment],
                root,
                state_file,
                state,
                changed_settings,
                synthesizer=changed_engine,
            )
            self.assertEqual(changed_engine.calls, 1)

    def test_slide_plans_still_accept_segment_state_and_wav_paths(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            wav_file = root / "segment_0001_host.wav"
            _write_tiny_wav(wav_file)
            state = {
                1: SegmentState(
                    index=1,
                    role="主持人",
                    voice="Chelsie",
                    source_line=2,
                    text_hash="hash",
                    wav_file=wav_file.name,
                    completed=True,
                    fingerprint="fingerprint",
                )
            }

            plans = build_slide_plans([ScriptBlock(1, 3, "开场")], root, state, skip_incomplete=False)

        self.assertEqual(len(plans), 1)
        self.assertEqual(plans[0].merged_segment_indexes, [1])
        self.assertEqual(plans[0].wav_paths, [wav_file])


class _JsonResponse:
    def __init__(self, status_code: int, payload: dict[str, object]) -> None:
        self.status_code = status_code
        self._payload = payload
        self.text = str(payload)

    def json(self) -> dict[str, object]:
        return self._payload


class _BytesResponse:
    def __init__(self, payload: bytes) -> None:
        self.payload = payload

    def __enter__(self) -> _BytesResponse:
        return self

    def __exit__(self, *_: object) -> None:
        return None

    def raise_for_status(self) -> None:
        return None

    def iter_content(self, chunk_size: int) -> list[bytes]:
        return [self.payload[:chunk_size], self.payload[chunk_size:]]


class _FakeEngine:
    def __init__(self) -> None:
        self.calls = 0

    def synthesize_to_wav(self, request: SynthesisRequest, output_file: Path) -> str | None:
        self.calls += 1
        _write_tiny_wav(output_file, sample_rate=request.sample_rate)
        return None


def _tiny_wav_bytes() -> bytes:
    with tempfile.TemporaryDirectory() as temp_dir:
        wav_file = Path(temp_dir) / "tiny.wav"
        _write_tiny_wav(wav_file)
        return wav_file.read_bytes()


def _write_tiny_wav(path: Path, sample_rate: int = 24000) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as writer:
        writer.setnchannels(1)
        writer.setsampwidth(2)
        writer.setframerate(sample_rate)
        writer.writeframes(b"\x00\x00" * 16)


if __name__ == "__main__":
    unittest.main()
