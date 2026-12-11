import os
import queue
import threading
import keyboard
import speech_recognition as sr
from vosk import Model, KaldiRecognizer
from tkinter import Tk, Label, Button, StringVar
from datetime import datetime

# Options
HOTKEY = "ctrl+alt"  # Hotkey
TASK_FILE = "tasks.txt"  # File
ENERGY_THRESHOLD = 400  # Voice
PAUSE_THRESHOLD = 0.8  # Pause


class VoiceRecorder:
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

    def shutdown(self):
        self.processing = False
        self.recording = False
        if self.stop_listening:
            self.stop_listening(wait_for_stop=False)
        self.root.destroy()


if __name__ == "__main__":
    root = Tk()
    app = VoiceRecorder(root)
    root.protocol("WM_DELETE_WINDOW", app.shutdown)
    root.mainloop()