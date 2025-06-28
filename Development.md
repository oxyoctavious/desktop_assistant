
## **To-Do (Future Ideas)**
Add  with Tkinter or PyQt



Add custom skills (calendar, notes, weather)

Continuous listening with hotword detection (e.g., porcupine or snowboy)

Deploy to Raspberry Pi for offline smart assistant


### New updates 
* Added new features regarding **system controls** mainly added controls regarding authentication or **Authentication Module**


🔐 Access Control Module
📌 Purpose:
Adds an authentication layer using a voice-based PIN, protecting critical system actions such as shutdown, file deletion, or system control.

✅ How It Works:
The voice PIN is stored securely in the .env file as VOICE_PIN.

Luna listens for phrases like:

"authenticate [pin]"

"reset access"

"what is my access"

If the correct PIN is detected in voice input, access is granted.
## still work in progress till date
🔄 Access Control Flow:
plaintext
Copy
Edit
User speaks → Luna transcribes query → Checks for PIN match

  └─✔ If correct → Sets is_authenticated = True

  └─✘ If incorrect or unauthenticated → Blocks critical commands

🔒 Protected Commands (Blocked Unless Authenticated):
Shutdown system

Delete files

Lock workstation

Control volume / Wi-Fi

Any action tagged as “sensitive”

🛠️ Environment Variable
Add this to .env:

env
Copy
Edit
VOICE_PIN="*****"
Use this in Python:

python
Copy
Edit
voice_pin = os.getenv("VOICE_PIN").lower()
🧠 Commands Available:
Command	Description
authenticate [pin]	Grants access if correct
reset access	Revokes access
what is my access	Tells user current access status



### Security Updates
🔐 Security Notes:
PIN is not hardcoded — pulled from .env

.env is excluded from version control via .gitignore

Optionally extend with:

Expiry timeout

Limited attempts

Multi-user authentication profiles

