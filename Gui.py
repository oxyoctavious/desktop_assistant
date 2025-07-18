from http.client import responses

from PIL.ImageOps import expand

from main import chat, takeCommand
import tkinter as tk
from tkinter import scrolledtext
import threading
import pyttsx3
import speech_recognition as sr


# Text to speech
def tts_say(text):
    def speak ():
        engine = pyttsx3.init()
        engine.say(text)
        engine.runAndWait()
    threading.Thread (target=speak).start()


# GUI classes
class lunastep1gui:
    def __init__(self, root):
        self.root = root
        self.root.title("Luna AI - step 1")
        self.root.geometry("600x500")

        # chat history
        self.text_area = scrolledtext.scrolledtext(root, wrap=tk.WORD, font=("Arial, 12"), state=tk.DISABLED)
        self.text_area.pack(padx=10, pady=10, fill=tk.both, expand=True)

        #Mick button
        self.mic_button = tk.Button(root, text="🎤 Speak", font=("Arial, 14"), command=self.handel_voice_input)
        self.mic_button.pack(pady=10)

        def handle_voice_input(self):
            threading.Thread(target=self.process_voice, daemon=True).start()


        def process_voice(self):
            self.append_chat("Luna", "Listening")
            query = takeCommand()
            self.append_chat("You", query)
            response = chat(query)
            self.append_chat("Luna", response)
            tts_say(response)

        def append_chat(self, speaker, message):
            self.text_area.cofig(state=tk.NORMAL)
            self.text_area.insert(tk.END, f"{speaker}: {message}\n")
            self.text_area.cofig(state=tk.DISABLED)
            self.text_area.see(tk.END)

            print("Launching GUI......")



if __name__=="__main__":

    root=tk.Tk()
    app = lunastep1gui(root)
    root.mainloop()



