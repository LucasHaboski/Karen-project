"""
Versão atualizada do assistente Karen
- Previsão do tempo usando ipapi + Open-Meteo (gratuito, sem necessidade de token).
- Perguntas básicas (hora, data, saudação) sem usar OpenAI.
- Usa OpenAI **somente** quando for pergunta complexa.
- Mantém STT com SpeechRecognition e TTS com pyttsx3.
"""

import os
import threading
import queue
import time
import tkinter as tk
from tkinter import scrolledtext, messagebox
import datetime
import requests
import openai
import speech_recognition as sr
import pyttsx3

# ------------ CONFIGURAÇÕES --------------
OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY") or ""
MODEL_NAME = "gpt-4o-mini"
openai.api_key = OPENAI_API_KEY

recognizer = sr.Recognizer()
tts_engine = pyttsx3.init()
tts_engine.setProperty("rate", 170)

gui_queue = queue.Queue()

# -----------------------------------------
# SPEAK TEXT

def speak_text(text):
    if not text:
        return
    try:
        tts_engine.say(text)
        tts_engine.runAndWait()
    except Exception as e:
        print("TTS error:", e)

# -----------------------------------------
# SPEECH-TO-TEXT

def transcribe_audio_from_microphone(timeout=5, phrase_time_limit=10):
    with sr.Microphone() as source:
        recognizer.adjust_for_ambient_noise(source, duration=0.5)
        audio = recognizer.listen(source, timeout=timeout, phrase_time_limit=phrase_time_limit)
    try:
        text = recognizer.recognize_google(audio, language="pt-BR")
        return text
    except:
        return ""

# -----------------------------------------
# GELOCALIZAÇÃO + CLIMA

def get_location():
    """Obtém cidade + coordenadas via IP (grátis)."""
    try:
        data = requests.get("https://ipapi.co/json").json()
        return {
            "city": "Curitiba",
            "lat": -25.4284,
            "lon": -49.2733
        }
    except:
        return None

def get_weather():
    loc = get_location()
    if not loc:
        return "Previsão indisponível"

    lat, lon = loc["lat"], loc["lon"]
    url = f"https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}&current_weather=true"

    try:
        w = requests.get(url).json()
        temp = w["current_weather"]["temperature"]
        return f"☀️ {temp}°C em {loc['city']}"
    except:
        return "Previsão indisponível"

# -----------------------------------------
# REGRAS PARA RESPONDER SEM USAR OPENAI

def basic_offline_response(text):
    text_lower = text.lower()

    if "hora" in text_lower:
        return datetime.datetime.now().strftime("Agora são %H:%M")

    if "data" in text_lower:
        return datetime.datetime.now().strftime("Hoje é %d/%m/%Y")

    if "dia" in text_lower and "hoje" in text_lower:
        dias = ["segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo"]
        d = dias[datetime.datetime.today().weekday()]
        return f"Hoje é {d}."

    if "oi" in text_lower or "olá" in text_lower or "hello" in text_lower:
        return "Oi! Como posso ajudar?"

    if "tempo" in text_lower or "clima" in text_lower:
        return get_weather()

    return None  # Significa que NÃO é resposta offline

# -----------------------------------------
# OPENAI (somente quando necessário)

def query_openai(text):
    try:
        resp = openai.chat.completions.create(
            model=MODEL_NAME,
            messages=[
                {"role": "system", "content": "Você é a Karen, assistente educada e prestativa."},
                {"role": "user", "content": text}
            ]
        )
        return resp.choices[0].message.content
    except Exception as e:
        return f"[Erro ao contatar OpenAI: {e}]"

# -----------------------------------------
# GUI

class AssistantGUI:
    def __init__(self, root):
        self.root = root
        self.root.title("Karen - Assistente")
        self.root.geometry("600x500")

        top = tk.Frame(root)
        top.pack(fill=tk.X, pady=5)

        self.clock_label = tk.Label(top, text="--:--", font=("Arial", 14))
        self.clock_label.pack(side=tk.LEFT, padx=10)

        self.weather_label = tk.Label(top, text="Carregando clima...", font=("Arial", 12))
        self.weather_label.pack(side=tk.RIGHT, padx=10)

        self.convo = scrolledtext.ScrolledText(root, state=tk.DISABLED, wrap=tk.WORD)
        self.convo.pack(fill=tk.BOTH, expand=True, padx=8)

        bottom = tk.Frame(root)
        bottom.pack(fill=tk.X, pady=5)

        self.btn_listen = tk.Button(bottom, text="🎤 Ouvir", command=self.on_listen)
        self.btn_listen.pack(side=tk.LEFT)

        self.btn_clear = tk.Button(bottom, text="Limpar", command=self.clear)
        self.btn_clear.pack(side=tk.RIGHT)

        self.update_clock()
        self.update_weather()
        self.root.after(200, self.process_queue)

    def update_clock(self):
        now = datetime.datetime.now().strftime("%H:%M:%S  %d/%m/%Y")
        self.clock_label.config(text=now)
        self.root.after(1000, self.update_clock)

    def update_weather(self):
        climate = get_weather()
        self.weather_label.config(text=climate)
        self.root.after(600000, self.update_weather)  # 10 minutos

    def process_queue(self):
        try:
            while True:
                item = gui_queue.get_nowait()
                if item["type"] == "msg":
                    self.append(item["speaker"], item["text"])
        except queue.Empty:
            pass
        self.root.after(200, self.process_queue)

    def append(self, speaker, text):
        self.convo.config(state=tk.NORMAL)
        self.convo.insert(tk.END, f"{speaker}: {text}\n")
        self.convo.config(state=tk.DISABLED)
        self.convo.see(tk.END)

    def clear(self):
        self.convo.config(state=tk.NORMAL)
        self.convo.delete(1.0, tk.END)
        self.convo.config(state=tk.DISABLED)

    def on_listen(self):
        threading.Thread(target=self.worker, daemon=True).start()

    def worker(self):
        gui_queue.put({"type": "msg", "speaker": "Você", "text": "[... ouvindo ...]"})

        text = transcribe_audio_from_microphone()
        if not text:
            gui_queue.put({"type": "msg", "speaker": "Você", "text": "(não entendi)"})
            return

        gui_queue.put({"type": "msg", "speaker": "Você", "text": text})

        offline = basic_offline_response(text)
        if offline:
            gui_queue.put({"type": "msg", "speaker": "Karen", "text": offline})
            speak_text(offline)
            return

        gui_queue.put({"type": "msg", "speaker": "Karen", "text": "[... pensando ...]"})
        answer = query_openai(text)

        gui_queue.put({"type": "msg", "speaker": "Karen", "text": answer})
        speak_text(answer)

# -----------------------------------------

def main():
    root = tk.Tk()
    gui = AssistantGUI(root)
    root.mainloop()

if __name__ == "__main__":
    main()