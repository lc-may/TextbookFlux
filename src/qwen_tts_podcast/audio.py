"""Pure Python WAV concatenation and MP3 encoding."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import wave


@dataclass(frozen=True)
class WavPart:
    path: Path


@dataclass(frozen=True)
class SilencePart:
    seconds: float


AudioPart = WavPart | SilencePart


class AudioProcessingError(RuntimeError):
    """Raised when local audio processing fails."""


def is_readable_wav(wav_file: Path) -> bool:
    try:
        with wave.open(str(wav_file), "rb") as reader:
            params = reader.getparams()
            return params.comptype == "NONE" and params.nframes > 0
    except (EOFError, wave.Error, OSError):
        return False


def concatenate_wav(parts: list[AudioPart], output_file: Path) -> None:
    if not parts:
        raise AudioProcessingError("No audio parts to concatenate.")

    first_wav = _first_wav_part(parts)
    if first_wav is None:
        raise AudioProcessingError("At least one WAV part is required.")

    with wave.open(str(first_wav.path), "rb") as first_reader:
        params = first_reader.getparams()
        if params.comptype != "NONE":
            raise AudioProcessingError(f"Unsupported compressed WAV format: {params.comptype}")

    output_file.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(output_file), "wb") as writer:
        writer.setparams(params)
        for part in parts:
            if isinstance(part, SilencePart):
                _write_silence(writer, params, part.seconds)
            else:
                _append_wav(writer, params, part.path)


def encode_wav_to_mp3(input_wav: Path, output_mp3: Path, bitrate_kbps: int) -> None:
    try:
        import lameenc
    except ImportError as exc:
        raise AudioProcessingError("Missing dependency: lameenc. Run python3 -m pip install -e .") from exc

    with wave.open(str(input_wav), "rb") as reader:
        params = reader.getparams()
        if params.comptype != "NONE":
            raise AudioProcessingError(f"Unsupported compressed WAV format: {params.comptype}")
        if params.sampwidth != 2:
            raise AudioProcessingError("MP3 encoding requires 16-bit PCM WAV input.")

        encoder = lameenc.Encoder()
        encoder.set_bit_rate(bitrate_kbps)
        encoder.set_in_sample_rate(params.framerate)
        encoder.set_channels(params.nchannels)
        encoder.set_quality(2)

        output_mp3.parent.mkdir(parents=True, exist_ok=True)
        with output_mp3.open("wb") as file_obj:
            while True:
                pcm = reader.readframes(8192)
                if not pcm:
                    break
                encoded = encoder.encode(pcm)
                if encoded:
                    file_obj.write(encoded)
            flushed = encoder.flush()
            if flushed:
                file_obj.write(flushed)


def _first_wav_part(parts: list[AudioPart]) -> WavPart | None:
    for part in parts:
        if isinstance(part, WavPart):
            return part
    return None


def _append_wav(writer: wave.Wave_write, expected_params: wave._wave_params, wav_file: Path) -> None:
    with wave.open(str(wav_file), "rb") as reader:
        params = reader.getparams()
        if params[:3] != expected_params[:3] or params.comptype != expected_params.comptype:
            raise AudioProcessingError(
                f"WAV format mismatch for {wav_file}: expected {expected_params}, got {params}"
            )
        while True:
            frames = reader.readframes(8192)
            if not frames:
                break
            writer.writeframes(frames)


def _write_silence(
    writer: wave.Wave_write,
    params: wave._wave_params,
    seconds: float,
) -> None:
    if seconds <= 0:
        return
    frame_count = int(round(params.framerate * seconds))
    frame_size = params.nchannels * params.sampwidth
    silence_chunk = b"\x00" * (frame_size * min(frame_count, 8192))
    frames_left = frame_count
    while frames_left:
        frames_to_write = min(frames_left, 8192)
        writer.writeframes(silence_chunk[: frame_size * frames_to_write])
        frames_left -= frames_to_write
