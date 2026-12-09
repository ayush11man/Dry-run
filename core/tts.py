"""The interviewer's voice (offline text-to-speech, runs in the background).

On Windows it uses the built-in Windows speech engine through PowerShell,
which is more reliable than calling pyttsx3 repeatedly from threads.
Elsewhere it falls back to pyttsx3.
"""
import subprocess
import sys
import threading


class _Proc:
    def __init__(self, p):
        self.p = p

    def is_alive(self):
        return self.p.poll() is None

    def stop(self):
        if self.is_alive():
            self.p.kill()


def speak_async(text, rate=0):
    """Start speaking; returns an object with .is_alive()."""
    if sys.platform == "win32":
        safe = text.replace("'", "''")
        cmd = ("Add-Type -AssemblyName System.Speech; "
               "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
               f"$s.Rate = {int(rate)}; $s.Speak('{safe}')")
        try:
            p = subprocess.Popen(["powershell", "-NoProfile", "-Command", cmd],
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                 creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            return _Proc(p)
        except Exception as e:  # noqa: BLE001
            print(f"[voice unavailable: {e}]")

    def run():
        try:
            import pyttsx3
            engine = pyttsx3.init()
            engine.say(text)
            engine.runAndWait()
            engine.stop()
        except Exception as e:  # noqa: BLE001
            print(f"[voice unavailable: {e}]")
    t = threading.Thread(target=run, daemon=True)
    t.start()
    return t
