#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""vosk_gui recording module -- start/stop of the background microphone listener"""

from __future__ import annotations

import threading
import speech_recognition as sr



class RecordingMixin:
    def start_recording(self):
        self.recording = True
        self.status_var.set("Talk...")
        self.indicator.config(bg="green")
        self.root.update()

        def callback(recognizer, audio):
            self.audio_queue.put(audio)

        self.stop_listening = self.recognizer.listen_in_background(
            sr.Microphone(),
            callback,
            phrase_time_limit=5
        )

        if not self.processing:
            self.processing = True
            threading.Thread(target=self.process_audio, daemon=True).start()

    def stop_recording(self):
        if self.recording and self.stop_listening:
            self.recording = False
            self.stop_listening(wait_for_stop=False)
            self.status_var.set("load...")
            self.root.update()
