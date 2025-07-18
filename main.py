import datetime
from dotenv import load_dotenv
import webbrowser
import openai
import playsound
import pyttsx3
import speech_recognition as sr
from gtts import gTTS
import subprocess
import ctypes
import pyautogui

# Api key
import os

from pyexpat.errors import messages
from tornado.web import authenticated

# Now we are creating voice access control for luna




load_dotenv()
openai.api_key = os.getenv("OPENAI_API_KEY")

#Setup the voice pin
voice_pin= os.getenv("VOICE_PIN")



is_authenticated = False

chatStr = ""
luna_active = True  # Track whether Luna is active

def chat(query):
    global chatStr
    print(chatStr)
    chatStr += f"User: {query}\n Luna: "
    response = openai.ChatCompletion.create(
        model="gpt-3.5-turbo",
        messages=[
            {"role": "system", "content": "You are a helpful assistant named Luna."},
            {"role": "user", "content": query}
        ],
        prompt=chatStr,
        temperature=0.7,
        max_tokens=256,
        top_p=1,
        frequency_penalty=0,
        presence_penalty=0
    )
    response_text = response["choices"][0]["message"]["content"]
    save_prompt_to_openai2(response_text)
    say(response_text)
    chatStr += f"User:{query}\nLuna: {response_text}\n"
    return response_text

def ai(prompt):
    text = f"OpenAI response for Prompt: {prompt}\n*************************\n\n"

    response = openai.ChatCompletion.create(
        model="gpt-3.5-turbo",
        messages=[
            {"role": "system", "content": "You are a helpful assistant."},
            {"role": "user", "content": prompt}
        ],
        temperature=0.7,
        max_tokens=256,
        top_p=1,
        frequency_penalty=0,
        presence_penalty=0
    )
    response_text = response["choices"][0]["message"]["content"]
    save_prompt_to_openai2(response_text)
    say(response_text)
    return  response_text

def save_prompt_to_openai2(prompt_text):
    with open("openai_log.txt", "a") as f:

        f.write(prompt_text + "\n")

def say(text):
    engine = pyttsx3.init()
    voices = engine.getProperty('voices')
    engine.setProperty('voice', voices[1].id)
    engine.say(text)
    engine.runAndWait()

def takeCommand():
    r = sr.Recognizer()
    with sr.Microphone() as source:
        print("Listening...")
        audio = r.listen(source)
        try:
            query = r.recognize_google(audio, language="en-in")
            print(f"You said: {query}")
            return query.lower()
        except:
            return ""



# adding the Authentication Flow

def authenticate_luna(query):
    global is_authenticated
    if voice_pin in query:
        say("Access granted.")
        is_authenticated = True
    elif "reset acess" in query:
        say("Access revoked.")
        is_authenticated = False
    elif "what is my access" in query:
        if is_authenticated:
            say("You are currently authenticated.")
        else:
            say("You are not authenticated.")

def perform_system_command(command):
    if not is_authenticated:
        say("Access denied. please authenticate first.")
        return
    command = command.lower()

    if "shutdown" in command:
        say("Shutting down the system.")
        os.system("shutdown /s /t 5")

    elif "restart" in command:
        say("Restarting the system")
        os.system("shutdown /r /t 5")

    elif "lock" in command:
        say("Locking the screen")
        ctypes.windll.user32.LockWorkStation()

    elif "open Notepad" in command:
        say("Opening Notepad.")
        subprocess.Popen(["notepad.exe"])

    elif "open vs code" in command:
        say("Opening Visual Studio Code")
        subprocess.Popen(["code"])

    elif "increase volume" in command:
        for _ in range(5):pyautogui.press("volumeup")
        say("Increasing Volume")

    elif "decrease volume" in command:
        for _ in range(5): pyautogui.press("volumedown")
        say("Decreasing Volume")

    else:
        say("Sorry, I don't recognize this system command")



if __name__ == '__main__':
    print('Welcome to Luna A.I')
    say("Luna AI Assistant activated")

    luna_active = False

    while True:
        query = takeCommand()

        if not query:
            continue



        # Wake word
        if "hey luna" in query:
            say("Yes, I’m listening.")
            luna_active = True
            continue

        # Exit
        if "luna quit" in query:
            say("Goodbye!")
            break

        # Only respond if activated
        if luna_active:
            # Handle Authentication first
            if "authenticate" in query or voice_pin in query.lower() or "reset access" in query or "what is my access"in query:
                authenticate_luna(query)
                continue

        # block sensitive commands if not authenticated
            if not authenticated and  any(word in query.lower() for word in ["delete", "shutdown", "lock", "control"]):
                say("Access denied. Please authenticate first.")
                continue




            if "reset chat" in query:
                chatStr = ""
                say("Chat history cleared.")
            elif "open youtube" in query:
                webbrowser.open("https://www.youtube.com")
            elif "the time" in query:
                time_now = datetime.datetime.now().strftime("%H:%M")
                say(f"The time is {time_now}")
            else:
                chat(query)

                if any(word in query.lower() for word in [
                    "shutdown", "restart", "lock", "open notepad",
                    "open vs code", "increase volume", "decrease volume"
                ]):
                    perform_system_command(query)
                    continue




if voice_pin is None:
    say("Voice PIN is not set. Please check your .env file.")
    exit(1)  # Exit safely instead of crashing



