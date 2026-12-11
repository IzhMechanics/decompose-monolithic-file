#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""vosk_gui interface module -- tkinter widgets, status labels and the hotkey wiring"""

from __future__ import annotations

import keyboard
from tkinter import (
    Label,
    Button,
    StringVar,
)
from vosk_gui_settings import HOTKEY



class InterfaceMixin:
    def setup_gui(self):
        self.status_var = StringVar()
        self.status_var.set("Press Ctrl+Alt")

        Label(self.root, text="VoiceRecorder", font=("Arial", 14)).pack(pady=5)
        self.status_label = Label(self.root, textvariable=self.status_var, wraplength=300)
        self.status_label.pack(pady=5)

        self.indicator = Label(self.root, text="", width=10, height=2, bg="red")
        self.indicator.pack(pady=5)

        Button(self.root, text="Exit", command=self.shutdown).pack(pady=5)

    def setup_hotkey(self):
        keyboard.add_hotkey(HOTKEY, self.toggle_recording, suppress=True)

    def toggle_recording(self):
        if not self.recording:
            self.start_recording()
        else:
            self.stop_recording()
