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
        self.root
