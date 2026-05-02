from __future__ import annotations


class PodcastVideoError(Exception):
    """Base error for podcast video pipeline."""


class BinaryNotFoundError(PodcastVideoError):
    """Required external binary (soffice, ffmpeg, ffprobe) not found."""


class ExportError(PodcastVideoError):
    """PPTX export via LibreOffice failed."""


class SlideMismatchError(PodcastVideoError):
    """Slide image indices do not match audio files."""


class FFmpegError(PodcastVideoError):
    """ffmpeg or ffprobe returned non-zero."""
