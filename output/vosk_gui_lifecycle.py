#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""vosk_gui lifecycle module -- object construction and clean shutdown"""

from __future__ import annotations

import queue
import speech_recognition as sr
from vosk_gui_settings import (ENERGY_THRESHOLD, PAUSE_THRESHOLD)



class LifecycleMixin:
    def __init__(self, root):
        self.root = root
        self.root.title("Voice")
        self.root.geometry("350x180")

        self.recognizer = sr.Recognizer()
        self.recognizer.energy_threshold = ENERGY_THRESHOLD
        self.recognizer.pause_threshold = PAUSE_THRESHOLD

        self.audio_queue = queue.Queue()
        self.setup_gui()
        self.setup_hotkey()

        self.recording = False
        self.processing = False
        self.stop_listening = None

    def shutdown(self):
        self.processing = False
        self.recording = False
        if self.stop_listening:
            self.stop_listening(wait_for_stop=False)
        self.root.destroy()
