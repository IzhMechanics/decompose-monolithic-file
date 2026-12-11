#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""vosk_gui audio module -- queue draining, recognition and task persistence"""

from __future__ import annotations

import queue
import speech_recognition as sr
from datetime import datetime
from vosk_gui_settings import TASK_FILE



class AudioMixin:
    def process_audio(self):
        while self.processing:
            try:
                audio = self.audio_queue.get(timeout=1)
                try:
                    text = self.recognizer.recognize_google(audio, language="ru-RU")
                    if text:
                        self.save_task(text)
                        self.status_var.set(f"recognized: {text[:50]}...")
                        self.root.update()
                except sr.UnknownValueError:
                    if self.recording:
                        self.status_var.set("unrecognized. repeat")
                        self.root.update()
                except Exception as e:
                    print(f"fail: {e}")

            except queue.Empty:
                if not self.recording:
                    continue

    def save_task(self, text):
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with open(TASK_FILE, "a", encoding="utf-8") as f:
            f.write(f"[{timestamp}] {text}\n")
