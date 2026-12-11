#!/usr/bin/env python3
# -*- coding: utf-8 -*-

from __future__ import annotations

from vosk_gui_audio import AudioMixin
from vosk_gui_interface import InterfaceMixin
from vosk_gui_lifecycle import LifecycleMixin
from vosk_gui_recording import RecordingMixin
from vosk_gui_settings import (
    HOTKEY,
    TASK_FILE,
    ENERGY_THRESHOLD,
    PAUSE_THRESHOLD,
)

class VoiceRecorder(InterfaceMixin, RecordingMixin, AudioMixin, LifecycleMixin):
    """Composed from InterfaceMixin, RecordingMixin, AudioMixin, LifecycleMixin -- see InterfaceMixin, RecordingMixin, AudioMixin, LifecycleMixin."""


from vosk_gui_cli import main
if __name__ == "__main__":
    raise SystemExit(main())
