import datetime
from dotenv import load_dotenv
import webbrowser
import openai
import playsound
import pyttsx3
import speech_recognition as sr
from gtts import gTTS

# Api key
import os
load_dotenv()
openai.api_key = os.getenv("OPENAI_API_KEY")


chatStr = ""
luna_active = True  # Track whether Luna is active

def chat(query):
    global chatStr
    print(chatStr)
    chatStr += f"User: {query}\n Luna: "
    response = openai.Completion.create(
        model="text-davinci-003",
        prompt=chatStr,
        temperature=0.7,
        max_tokens=256,
        top_p=1,
        frequency_penalty=0,
        presence_penalty=0
    )
    response_text = response["choices"][0]["text"]
    save_prompt_to_openai2(response_text)
    say(response_text)
    chatStr += f"{response_text}\n"
    return response_text

def ai(prompt):
    text = f"OpenAI response for Prompt: {prompt}\n*************************\n\n"

    response = openai.Completion.create(
        model="text-davinci-003",
        prompt=prompt,
        temperature=0.7,
        max_tokens=256,
        top_p=1,
        frequency_penalty=0,
        presence_penalty=0
    )
    text += response["choices"][0]["text"]
    save_prompt_to_openai2(text)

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



if __name__ == '__main__':
    print('Welcome to Luna A.I')
    say("Luna AI Assistant activated")

    luna_active = False

    while True:
        query = takeCommand()

        if not query:
            continue

        # Wake word
        if "hey vedant" in query:
            say("Yes, I’m listening.")
            luna_active = True
            continue

        # Exit
        if "luna quit" in query:
            say("Goodbye!")
            break

        # Only respond if activated
        if luna_active:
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
