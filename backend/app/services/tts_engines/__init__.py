"""Interchangeable speech engines.

Each engine implements :class:`~.base.SpeechEngine`. Everything else in the app (jobs, audio processing, history,
timeline, subtitles, export) is shared and only talks to that interface, so adding an engine means writing one class and
registering it in ``context.py``.

Nothing in this package imports PyTorch, VoxCPM or ``edge_tts`` at module level: optional libraries are only imported
when the engine that needs them is actually used.
"""

from .base import Availability, Clip, EngineRegistry, Speaker, SpeechEngine, VoiceSelection

__all__ = ["Availability", "Clip", "EngineRegistry", "Speaker", "SpeechEngine", "VoiceSelection"]
