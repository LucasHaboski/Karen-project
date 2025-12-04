
"""
assistant_base.py

Simple voice assistant prototype to run on a desktop (Windows/Linux/macOS).
Features:
 - Tkinter GUI with clock, conversation panel and "Listen" button
 - Speech-to-text using speech_recognition (Google by default)
 - Send text to OpenAI Chat API (you must set OPENAI_API_KEY env var or paste your key)
 - Text-to-speech using pyttsx3 (offline)
 - Threaded flow to keep GUI responsive

Requirements (install with pip):
 pip install openai speechrecognition pyttsx3 pyaudio

Notes:
 - On Windows, installing pyaudio can require a binary wheel. If pip install pyaudio fails,
   look for prebuilt wheels or use pipwin: `pip install pipwin` then `pipwin install pyaudio`.
 - You can replace STT backend with local Whisper or other services if desired.
"""

import os
import threading
import queue
import time
import tkinter as tk
from tkinter import scrolledtext, messagebox
import datetime
from openai import OpenAI
import speech_recognition as sr
import pyttsx3

# ---------- Configuration ----------
# You can set OPENAI_API_KEY as an environment variable, or paste it here (not recommended).
OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY") or ""
# Example: os.environ["OPENAI_API_KEY"] = "sk-..."

MODEL_NAME = "gpt-4o-mini"  # Change if you prefer another model available to you
# -----------------------------------

# TTS engine (pyttsx3)
tts_engine = pyttsx3.init()
tts_engine.setProperty("rate", 170)

# Speech recognizer
recognizer = sr.Recognizer()

# Thread-safe queue to send events to GUI thread
gui_queue = queue.Queue()

# ---------- Helper functions ----------

def speak_text(text):
    """Speak text using pyttsx3 (blocking)."""
    if not text:
        return
    try:
        tts_engine.say(text)
        tts_engine.runAndWait()
    except Exception as e:
        print("TTS error:", e)

def transcribe_audio_from_microphone(timeout=5, phrase_time_limit=10):
    """Listen from default microphone and return a string transcription.
       Uses Google's free web STT inside speech_recognition (requires internet).
       You can replace this implementation with Whisper or other providers.
    """
    with sr.Microphone() as source:
        recognizer.adjust_for_ambient_noise(source, duration=0.6)
        print("Listening...")
        audio = recognizer.listen(source, timeout=timeout, phrase_time_limit=phrase_time_limit)
    try:
        text = recognizer.recognize_google(audio, language="pt-BR")
        print("Recognized:", text)
        return text
    except sr.WaitTimeoutError:
        return ""
    except sr.UnknownValueError:
        return ""
    except sr.RequestError as e:
        # Could not request results from STT service
        print("Speech recognition request error:", e)
        return ""
    
client = OpenAI(api_key=OPENAI_API_KEY)

def query_openai_chat(prompt, system_prompt=None, model=MODEL_NAME, temperature=0.2):
    """Send prompt to OpenAI Chat API using the new openai>=1.0 syntax."""
    if not OPENAI_API_KEY:
        raise RuntimeError(
            "OpenAI API key not configurada. Defina OPENAI_API_KEY nas variáveis de ambiente."
        )

    messages = []
    if system_prompt:
        messages.append({"role": "system", "content": system_prompt})
    messages.append({"role": "user", "content": prompt})

    try:
        resp = client.chat.completions.create(
            model=model,
            messages=messages,
            temperature=temperature,
            max_tokens=512
        )

        return resp.choices[0].message.content.strip()

    except Exception as e:
        print("Erro na API:", e)
        return f"[Erro ao contatar OpenAI: {e}]"

# ---------- GUI and worker logic ----------

class AssistantGUI:
    def __init__(self, root):
        self.root = root
        self.root.title("Karen - Assistente (Protótipo)")
        self.root.geometry("600x480")

        # Top bar: clock and weather placeholder
        top_frame = tk.Frame(root)
        top_frame.pack(fill=tk.X, padx=8, pady=6)

        self.clock_label = tk.Label(top_frame, text="", font=("Helvetica", 14))
        self.clock_label.pack(side=tk.LEFT)

        self.weather_label = tk.Label(top_frame, text="☀️ --°C  (previsão)", font=("Helvetica", 12))
        self.weather_label.pack(side=tk.RIGHT)

        # Conversation display
        self.convo = scrolledtext.ScrolledText(root, wrap=tk.WORD, state=tk.DISABLED, height=20)
        self.convo.pack(fill=tk.BOTH, expand=True, padx=8)

        # Bottom controls
        bottom_frame = tk.Frame(root)
        bottom_frame.pack(fill=tk.X, padx=8, pady=6)

        self.listen_btn = tk.Button(bottom_frame, text="🎤 Ouvir (Pressione)", command=self.on_listen_pressed)
        self.listen_btn.pack(side=tk.LEFT, padx=4)

        self.stop_btn = tk.Button(bottom_frame, text="⏹️ Parar áudio", command=self.on_stop_pressed)
        self.stop_btn.pack(side=tk.LEFT, padx=4)

        self.clear_btn = tk.Button(bottom_frame, text="🧹 Limpar", command=self.clear_convo)
        self.clear_btn.pack(side=tk.RIGHT, padx=4)

        # Flag to stop TTS if needed
        self._stop_tts = False

        # Start clock updater
        self.update_clock()
        # Start GUI queue processor
        self.root.after(200, self.process_gui_queue)

    def update_clock(self):
        now = datetime.datetime.now().strftime("%H:%M:%S  %d/%m/%Y")
        self.clock_label.config(text=now)
        self.root.after(1000, self.update_clock)

    def append_conversation(self, speaker, text):
        self.convo.configure(state=tk.NORMAL)
        if speaker == "user":
            self.convo.insert(tk.END, f"Você: {text}\n", "user")
        else:
            self.convo.insert(tk.END, f"Karen: {text}\n", "assistant")
        self.convo.see(tk.END)
        self.convo.configure(state=tk.DISABLED)

    def clear_convo(self):
        self.convo.configure(state=tk.NORMAL)
        self.convo.delete(1.0, tk.END)
        self.convo.configure(state=tk.DISABLED)

    def process_gui_queue(self):
        """Process items pushed by worker threads."""
        try:
            while True:
                item = gui_queue.get_nowait()
                typ = item.get("type")
                if typ == "append":
                    self.append_conversation(item.get("speaker"), item.get("text"))
                elif typ == "error":
                    messagebox.showerror("Erro", item.get("text"))
                elif typ == "weather":
                    self.weather_label.config(text=item.get("text"))
        except queue.Empty:
            pass
        self.root.after(200, self.process_gui_queue)

    def on_stop_pressed(self):
        # Stop TTS playback (pyttsx3 does not provide direct stop across platforms reliably)
        # We set a flag that any long-running TTS loops should check.
        self._stop_tts = True

    def on_listen_pressed(self):
        # Run listening + processing in a separate thread
        thread = threading.Thread(target=self.listen_and_respond, daemon=True)
        thread.start()

    def listen_and_respond(self):
        try:
            gui_queue.put({"type": "append", "speaker": "user", "text": "[... ouvindo ...]"})
            text = transcribe_audio_from_microphone()
            if not text:
                gui_queue.put({"type": "append", "speaker": "user", "text": "(não entendi nada)"})
                return
            # replace the "[... ouvindo ...]" line with actual user text:
            gui_queue.put({"type": "append", "speaker": "user", "text": text})

            # Build a prompt for the assistant (you can customize system prompt)
            system_prompt = "Você é um assistente virtual útil, conciso e em português brasileiro."
            gui_queue.put({"type": "append", "speaker": "assistant", "text": "[... pensando ...]"})
            response_text = query_openai_chat(text, system_prompt=system_prompt)

            # Replace thinking with actual response
            gui_queue.put({"type": "append", "speaker": "assistant", "text": response_text})

            # Speak the response (blocking)
            speak_text(response_text)
        except Exception as e:
            gui_queue.put({"type": "error", "text": str(e)})


def main():
    # Verifica se a variável de ambiente existe
    if not os.getenv("OPENAI_API_KEY"):
        root = tk.Tk()
        root.withdraw()
        messagebox.showwarning(
            "Chave OpenAI ausente",
            "Nenhuma chave OPENAI_API_KEY configurada. Defina a variável de ambiente ou edite o arquivo para inserir sua chave."
        )
        root.destroy()
        return  # evita continuar sem chave

    root = tk.Tk()
    app = AssistantGUI(root)
    root.mainloop()

if __name__ == "__main__":
    main()

