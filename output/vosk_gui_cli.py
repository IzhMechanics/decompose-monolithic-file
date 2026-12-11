#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""vosk_gui_cli -- command line entry, moved verbatim from the original monolith"""

from __future__ import annotations

from tkinter import Tk
from vosk_gui import VoiceRecorder

def main(argv: list[str] | None = None) -> int:
    root = Tk()
    app = VoiceRecorder(root)
    root.protocol("WM_DELETE_WINDOW", app.shutdown)
    root.mainloop()

    return 0
