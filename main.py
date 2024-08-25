import datetime
import os
import webbrowser
import openai
import playsound
import pyttsx3
import speech_recognition as sr
from gtts import gTTS


# Define OpenAI API key
api_key = "AIzaSyC3huP4vSD9lZ1xN7e5N2eYCpJ9LKY2N3s"
openai.api_key = api_key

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
    with open("open_ai2.py", "a") as f:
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
        audio = r.listen(source)
        try:
            print("Listening...")
            query = r.recognize_google(audio, language="en-in")
            if "hey luna" in query:
                completion = openai.ChatCompletion.creat(model="gpt-3.5-turbo",
                                                         messages=[{"role": "user", "content": query}])
                text = completion.choices[0].message.content
                speech = gTTS(text=text, language="en-in", slow=False, tld="com.au")
                speech.save("welcome1.mp3")
                playsound.playsound("welcome1.mp3")

            print(f"You said: {query}")
            return query
        except Exception as e:
            return "Sorry, an error occurred."


if __name__ == '__main__':
    print('Welcome to Luna A.I')
    say("Luna AI")
    while True:
        print("Listening...")
        query = takeCommand()

        if "luna quit" in query.lower():
            say("Goodbye!")
            luna_active = False

        if luna_active:
            sites = [
                ["youtube", "https://www.youtube.com"],
                ["wikipedia", "https://www.wikipedia.com"],
                ["google", "https://www.google.com"],
                ["gmail", "https://mail.google.com"],
                ["whatsapp", "https://web.whatsapp.com"]
            ]

            for site in sites:
                if f"Open {site[0]}".lower() in query.lower():
                    say(f"Opening {site[0]} sir...")
                    webbrowser.open(site[1])

            if "open music" in query:
                musicPath = "C:/path/to/your/music.mp3"  # Replace with your music file path
                os.system(f"start {musicPath}")

            elif "the time" in query:
                hour = datetime.datetime.now().strftime("%H")
                minute =  datetime.datetime.now().strftime("%M")
                say(f"Sir, the time is {hour} hours and {minute} minutes")

            elif "open facetime" in query.lower():
                say("Sorry, I can't open FaceTime on Windows.")

            elif "open pass" in query.lower():
                say("Sorry, I can't open Passky on Windows.")

            elif "Using artificial intelligence" in query:
                ai(query)

            elif "luna" in query.lower():
                say("Welcome back!")
                luna_active = True

            elif "reset chat" in query.lower():
                chatStr = ""

            else:
                print("Chatting...")
                chat(query)