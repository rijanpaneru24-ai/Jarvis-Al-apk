import os, time, threading, base64, tempfile, requests
from pathlib import Path
from kivy.app import App
from kivy.clock import Clock
from kivy.lang import Builder
from kivy.properties import StringProperty, BooleanProperty
from kivy.uix.boxlayout import BoxLayout
from kivy.utils import platform

KV = """
<JarvisRoot>:
    orientation: "vertical"
    padding: "18dp"
    spacing: "10dp"
    canvas.before:
        Color:
            rgba: (0.025, 0.045, 0.10, 1)
        Rectangle:
            pos: self.pos
            size: self.size
    Label:
        text: "J A R V I S"
        font_size: "30sp"
        bold: True
        color: (0.25, 0.78, 1, 1)
        size_hint_y: None
        height: "54dp"
    Label:
        text: root.status
        color: (0.75, 0.88, 1, 1)
        size_hint_y: None
        height: "34dp"
    TextInput:
        id: api_key
        hint_text: "Sarvam API key (kept on this device)"
        password: True
        multiline: False
        size_hint_y: None
        height: "48dp"
    Spinner:
        id: lang
        text: "Nepali"
        values: ["Nepali", "Hindi", "English"]
        size_hint_y: None
        height: "48dp"
    TextInput:
        id: speaker
        text: "simran_en_customer"
        hint_text: "Sarvam Bulbul v4 speaker ID"
        multiline: False
        size_hint_y: None
        height: "48dp"
    Button:
        text: "START LISTENING — say Hey Assistant"
        on_release: root.start_listening(api_key.text, lang.text, speaker.text)
        size_hint_y: None
        height: "54dp"
        background_color: (0.04, 0.42, 0.75, 1)
    Button:
        text: "STOP LISTENING"
        on_release: root.stop_listening()
        size_hint_y: None
        height: "48dp"
    TextInput:
        id: conversation
        hint_text: "Conversation appears here..."
        readonly: True
        size_hint_y: 1
    BoxLayout:
        size_hint_y: None
        height: "48dp"
        spacing: "8dp"
        Button:
            text: "PLAY"
            on_release: root.player_action("play")
        Button:
            text: "PAUSE"
            on_release: root.player_action("pause")
        Button:
            text: "STOP"
            on_release: root.player_action("stop")
"""

LANG_CODES = {"Nepali": "ne-IN", "Hindi": "hi-IN", "English": "en-IN"}
STT_URL = "https://api.sarvam.ai/speech-to-text"
CHAT_URL = "https://api.sarvam.ai/v2/chat/completions"
TTS_URL = "https://api.sarvam.ai/text-to-speech"

class JarvisRoot(BoxLayout):
    status = StringProperty("Ready • Add your Sarvam API key")
    listening = BooleanProperty(False)

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.api_key = ""
        self.language = "Nepali"
        self.speaker = "simran_en_customer"
        self._worker = None
        self._recorder = None
        self._player = None
        self._last_audio = None
        self._wake_seen = False
        self._stop_event = threading.Event()
        self._history = []

    def set_status(self, value):
        Clock.schedule_once(lambda dt: setattr(self, "status", value), 0)

    def add_line(self, who, text):
        def update(_dt):
            box = self.ids.conversation
            box.text += f"{who}: {text}\\n\\n"
            box.cursor = (0, len(box.text))
        Clock.schedule_once(update, 0)

    def start_listening(self, key, language, speaker):
        if not key.strip():
            self.set_status("Please enter your Sarvam API key.")
            return
        if self.listening:
            return
        self.api_key = key.strip()
        self.language = language
        self.speaker = speaker.strip() or "simran_en_customer"
        self._wake_seen = False
        self._stop_event.clear()
        self.listening = True
        self.set_status("Listening in foreground • Say “Hey Assistant”")
        self._worker = threading.Thread(target=self._listen_loop, daemon=True)
        self._worker.start()

    def stop_listening(self):
        self.listening = False
        self._stop_event.set()
        self._release_recorder()
        self.set_status("Listening stopped")

    def _android_recorder_start(self, path):
        from jnius import autoclass
        MediaRecorder = autoclass("android.media.MediaRecorder")
        recorder = MediaRecorder()
        recorder.setAudioSource(1)       # MIC
        recorder.setOutputFormat(2)      # MPEG_4
        recorder.setAudioEncoder(3)      # AAC
        recorder.setOutputFile(str(path))
        recorder.prepare()
        recorder.start()
        self._recorder = recorder

    def _release_recorder(self):
        try:
            if self._recorder:
                try:
                    self._recorder.stop()
                except Exception:
                    pass
                self._recorder.reset()
                self._recorder.release()
        except Exception:
            pass
        self._recorder = None

    def _record_chunk(self):
        if platform != "android":
            raise RuntimeError("Microphone recording requires the Android APK.")
        path = Path(App.get_running_app().user_data_dir) / f"jarvis_{int(time.time()*1000)}.m4a"
        self._android_recorder_start(path)
        time.sleep(4.0)
        self._release_recorder()
        return path

    def _listen_loop(self):
        try:
            from android.permissions import request_permissions, Permission
            request_permissions([Permission.RECORD_AUDIO])
            time.sleep(1.0)
        except Exception:
            pass
        while self.listening and not self._stop_event.is_set():
            path = None
            try:
                path = self._record_chunk()
                if path.exists() and path.stat().st_size > 1000:
                    transcript = self._transcribe(path)
                    if transcript:
                        self.add_line("You", transcript)
                        lower = transcript.lower()
                        if not self._wake_seen:
                            if "hey assistant" in lower or "हे असिस्टेन्ट" in lower or "हे असिस्टेंट" in lower:
                                self._wake_seen = True
                                self.set_status("I'm listening • Ask your question")
                                remainder = lower.split("hey assistant", 1)[-1].strip()
                                if remainder:
                                    self._respond(transcript)
                            else:
                                self.set_status("Waiting for “Hey Assistant”…")
                        else:
                            if transcript.strip():
                                self._respond(transcript)
                                self._wake_seen = False
                                self.set_status("Waiting for “Hey Assistant”…")
            except Exception as exc:
                self.set_status(f"Audio/API error: {str(exc)[:100]}")
                time.sleep(1)
            finally:
                try:
                    if path and path.exists():
                        path.unlink()
                except Exception:
                    pass

    def _transcribe(self, path):
        headers = {"api-subscription-key": self.api_key}
        with open(path, "rb") as audio:
            response = requests.post(
                STT_URL, headers=headers,
                files={"file": ("voice.m4a", audio, "audio/mp4")},
                data={"model": "saaras:v4", "mode": "transcribe"},
                timeout=45
            )
        response.raise_for_status()
        data = response.json()
        return (data.get("transcript") or "").strip()

    def _respond(self, user_text):
        try:
            self.set_status("Jarvis is thinking…")
            self._history.append({"role": "user", "content": user_text})
            headers = {"api-subscription-key": self.api_key, "Content-Type": "application/json"}
            body = {
                "model": "sarvam-105b-conversations",
                "messages": [
                    {"role": "system", "content": "You are Jarvis, a concise, helpful voice assistant. Reply in the user's language when possible. Support Nepali, Hindi and English."}
                ] + self._history[-10:]
            }
            r = requests.post(CHAT_URL, headers=headers, json=body, timeout=60)
            r.raise_for_status()
            answer = r.json()["choices"][0]["message"]["content"]
            self._history.append({"role": "assistant", "content": answer})
            self.add_line("Jarvis", answer)
            self._speak(answer)
            self.set_status("Waiting for “Hey Assistant”…")
        except Exception as exc:
            self.set_status(f"Jarvis error: {str(exc)[:100]}")

    def _speak(self, text):
        lang_code = LANG_CODES.get(self.language, "ne-IN")
        headers = {"api-subscription-key": self.api_key, "Content-Type": "application/json"}
        payload = {
            "text": text[:2500],
            "model": "bulbul:v4-flash",
            "speaker": self.speaker,
            "target_language_code": lang_code
        }
        r = requests.post(TTS_URL, headers=headers, json=payload, timeout=60)
        r.raise_for_status()
        audio_b64 = r.json()["audios"][0]
        audio_bytes = base64.b64decode(audio_b64)
        out = Path(App.get_running_app().user_data_dir) / "jarvis_reply.wav"
        out.write_bytes(audio_bytes)
        self._last_audio = str(out)
        self._play_file(self._last_audio)

    def _play_file(self, path):
        if platform != "android":
            return
        from jnius import autoclass
        MediaPlayer = autoclass("android.media.MediaPlayer")
        try:
            if self._player:
                self._player.release()
        except Exception:
            pass
        self._player = MediaPlayer()
        self._player.setDataSource(path)
        self._player.prepare()
        self._player.start()

    def player_action(self, action):
        try:
            if not self._player:
                self.set_status("No Jarvis audio to play yet.")
                return
            if action == "play":
                if self._last_audio:
                    self._play_file(self._last_audio)
                else:
                    self._player.start()
            elif action == "pause" and self._player.isPlaying():
                self._player.pause()
            elif action == "stop":
                self._player.stop()
                self._player.release()
                self._player = None
            self.set_status(f"Audio: {action}")
        except Exception as exc:
            self.set_status(f"Player error: {str(exc)[:80]}")

class JarvisApp(App):
    def build(self):
        self.title = "Jarvis AI"
        return JarvisRoot()

if __name__ == "__main__":
    Builder.load_string(KV)
    JarvisApp().run()
