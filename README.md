# Lukas

Your private assistant. Double-click **Start Lukas.cmd** to start it. Closing the window keeps Lukas running next to the clock;
right-click its icon there and choose **Quit Lukas** to stop it.

The window and live voice are based on [JARVIS Mark LVIII by FatihMakes](app/NOTICE.md) (CC BY-NC 4.0: personal use only, not commercial).

- **Talk:** just speak. Lukas never sleeps while it is running, so the microphone is sent live to Google Gemini the whole time.
  Press the **MIC** button to mute it when you want privacy.
- **Pressing things:** say what to press and in which app, such as "press Play in Spotify". Lukas reads the real button positions, and finds unnamed ones by sight. For that, a picture of that window goes to Gemini.
- **Browser:** Lukas works in your default browser with no setup. It asks before pressing buttons that send, post, delete or install, and never presses payment buttons.
- **Windows and programs:** Lukas can change settings, install or remove programs, and run commands with admin rights. Every command that changes something is shown in full, and only your own click on CONFIRM runs it.
- **CONNECT:** opens the setup page for your Chrome, Gmail, and Telegram, with steps for each.
- **SETUP:** voice, keys, and **Auto-start** with Windows. **CONTROLS:** morning brief and push-to-talk. **LOOK:** colors and layout.
- **Phone app:** say "connect my phone" to install Lukas on an Android phone and link it to this PC. No Wi-Fi is needed: they link on the phone's hotspot, or else through a public relay (EMQX or HiveMQ) that only sees encrypted messages. The app is in `phone/`; rebuild it with `python phone/build.py`.
- **Screens:** "show my phone screen" puts the phone's screen inside Lukas, to work with mouse and keyboard. The monitor button in the phone app shows the PC's screen (view only). Both are fastest on the phone's hotspot.
- **Chess:** "play this chess game" plays the board in the browser against a site's computer opponent with Stockfish (`engines/stockfish`); "coach me" follows the game and shows the best move while you make it, and "best move" answers once; both on computer, analysis and puzzle pages. Not for games against people.
- **Long jobs:** "keep going until I say stop" runs a background worker; move the mouse to stop it.
- **Your mouse stays yours:** each of Lukas's clicks borrows the pointer for a split second and puts it back. Say "stop" or press Esc to end a long job.
- **Second brain:** "share my folder C:\\path" then ask about your notes or code; answers name the file and line. Password files are never read.
- **Show me:** "show me where to change my microphone" draws a box and arrow over the app; you click.
- **Skills:** "remember how to start my bot", later "start my bot".
- **MCP:** "set up MCP" opens `data/mcp_servers.json`; add servers you trust.
- **Emergency stop:** Ctrl+Alt+X stops jobs, speech, the camera and waiting questions (Windows).
- **Guardian:** alerts for CPU, memory, disk, battery, temperature; "turn alerts off", "warn me below 30% battery".
- **Voice:** "use a deep / high / robot / echo / radio voice", "normal voice".
- **Crash recovery:** `Start Lukas.cmd` runs `app/supervisor.py`, which restarts him up to three times in ten minutes.
- **Hands-free (both off unless asked):** "turn on the wake word" (then start with "Hey Lukas"), "turn on gestures" (webcam; open hand stops him, fist mutes, two fingers the globe).
- **Companion:** he comments on his own when something on screen is worth it (warnings, tips, ideas). "Be quiet" turns it off; "keep me company" turns it back on. The screen pictures go to Google.
- **ElevenLabs voice (optional):** say "set up ElevenLabs", type your key in the box and pick a voice. Google still listens and thinks; only the words are sent to ElevenLabs. If it cannot speak, the normal voice takes over.
- **Local Only:** the CONTROLS panel (or "go local") switches to a conversation that runs on this PC: Whisper, Ollama and the Windows voice, with Lukas's own connections to anything else refused. English only, usually 1 to 7 s to answer on a 4-core CPU. Say "open" or "close" and an app's name (then press CONFIRM), "minimize", "switch to", "set the volume to 40", or ask the time. Not a firewall: other programs keep their internet access.
- **Stability test:** `python tools/soak.py --minutes 45` runs the window and an offline conversation under time, memory and CPU limits.
- **Window:** click a side panel's header to fold it. CONTROLS → FLOATING MODE leaves a small sphere on top; double-click it to return. A background task's view has PAUSE and STOP.
- **Linux (experimental):** `./start-lukas.sh`. The tests pass and the window opens on Ubuntu 24.04, checked by GitHub on every push; never used on a real Linux desktop with a microphone.
- **Setup:** `Install Lukas.cmd` installs what is missing. API keys are kept in Windows Credential Manager; passwords are never saved to memory.
- **Remote Control** opens a page to your Wi-Fi only after you press it. Avoid it on shared Wi-Fi.

## What Lukas will and won't do

- It asks before sending, deleting, moving, clicking, typing, or running commands. No answer within 5 minutes means no.
- After any action that needed approval, a line in [brackets] shows what really happened. Lukas's code writes it, not the AI. If the AI claims an action with no such line, don't trust the claim.
- It won't type passwords, codes, or card details, and it refuses buttons that look like payments. That check reads button text, so still read each approval.
- Every AI you connect can read your email, calendar, and files. To keep one of these on this PC only, tick it in Settings under **You and your privacy**. The **Private** button does that for a whole chat.
- Keys and sign-ins are encrypted for your Windows account. Chat history and reminders in `data` are not encrypted.

## For developers

`app/` is the window and voice, `app/core/lukas_bridge.py` connects it to the skills in `lukas/tools/`. `lukas/agent.py` answers on Telegram. Run the tests with `.venv\Scripts\python -m pytest -q`.
