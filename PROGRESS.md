# Lukas progress checklist

Last updated 2026-12-27. **Tested** means an automated test or a real run on this Windows 11 PC.
**Not re-tested** means the code is there but was not exercised in the latest round.

| # | Feature | State | What works | What is missing or unproven |
|---|---|---|---|---|
| 1 | Planning and task execution | Partial | Background task engine, `keep_going` screen worker, routines | No planner you can watch and edit; long screen jobs not tried on real sites |
| 2 | Local AI (Ollama) and cloud | Partial | Ollama for the text agent and notes search; Gemini for voice | The desktop voice still needs Gemini; no "Local only" switch. A local screen look takes about a minute on this PC |
| 3 | Memory and semantic search | Done | Long-term memory, preferences, notes search by words and by meaning (tested with the local model) | Search reads only folders you share |
| 4 | Screen understanding and OCR | Done, not re-tested | Live screen pictures, on-screen controls, OCR fallback, companion remarks | OCR not measured; screen pictures go to Google |
| 5 | Teaching overlays | Done | `show_me` draws a box, arrow and caption | Not tried on your real apps |
| 6 | Windows and browser control | Done | Press, type, scroll in apps; Chrome control; built-in browser | Built-in browser may not play some video |
| 7 | Voice | Partial | Live conversation, interrupt, optional wake word, voice effects | No real emotion detection (the model does not offer it); your own voice not tried with the wake word |
| 8 | Personality | Done | Relaxed by default, told to turn serious when it matters | The serious tone is not automatically tested |
| 9 | Android companion | Done, partly re-tested | Secure pairing, voice, reads notifications, PC controls the phone, phone views the PC | PC screen on the phone is view only; rebuild and reinstall to get the latest phone changes |
| 10 | Discord, Telegram, Gmail, calendar | Partial | Telegram, Gmail and calendar code (needs your sign-in), not re-tested | **No Discord connection** (needs your bot token) |
| 11 | MCP, plugins, skills | Done | MCP client, plugins, taught skills (tested with a test server) | No third-party MCP server tried |
| 12 | Proactive and 24/7 | Partial | Companion, scheduled routines, tray, start-on-login switch | Start-on-login is **off** until you turn it on |
| 13 | Coding, projects, files | Present, not re-tested | Code helper, project agent, file organiser | No new work in this round |
| 14 | Monitoring and crash recovery | Done | Alerts for CPU, memory, disk, battery; restart after a crash (tested) | A real crash of the full app not forced |
| 15 | Privacy, approvals, emergency stop | Partial | Confirmations, password and bank pages hidden, Ctrl+Alt+X, API keys in Windows Credential Manager (tested), passwords never remembered or sent, log rotates and blanks keys | No Local Only mode; stop keys are Windows only; the Secret Service on Linux never tried |
| 16 | Windows and Linux | Windows only | Tested on Windows 11 | **Linux never run**; some features are Windows only |

## Interface

- Done: navy and cyan theme, glowing animated AI sphere (about 5 ms a frame), larger minimum text size, empty "only Lukas" screen (F2), in-window browser and viewers.
- Partial: the side panels have the new colours but the same layout.

## Known gaps in this review

The project is large and was not audited line by line. The list above covers what was built or exercised.

## Upgrade requested 2026-12-27

| Item | State | Notes |
|---|---|---|
| 1. Fully offline voice | Done, English only | See the measurements below. Tried with the user's own microphone: 3 of 3 complete sentences understood, one word wrong. App commands by fixed phrase, with CONFIRM. No Arabic (Windows has no Arabic voice here); offline wake word not tested |
| 2. Local Only / Hybrid / Cloud modes | Partial | Local Only and normal (cloud) done, with button, voice tool and badge; no Hybrid mode. Guard covers Lukas's own process, not other programs |
| 3. Autonomous agent with a task screen | Partial | A plan is asked for first and shown (seen from the real model), live steps, pause, resume, stop. The plan is not ticked off step by step |
| 4. Emotional intelligence | Partial | Opt-in "adapt to my mood" instruction to the online model, which hears the voice. No local tone analysis; not judged in a real conversation |
| 5. Discord | Skipped | The user chose to skip it (2026-12-28) |
| 6. Complete GUI redesign | Partial | Sphere, theme, folding panels, floating mode, and pages for privacy, devices, skills and tool servers |
| 7. Encrypted secrets | Done (Windows) | Keys move on the next start; tested on a copy with the real Credential Manager. `lukas` package secrets were already encrypted |
| 8. Linux | Partial | Installs, 248 tests pass and the window opens on Ubuntu 24.04 (GitHub runs this on every push). Never tried on a real desktop: sound, screen reading, clicking and Wayland are unknown |
| 9. Android | Partial | New "PC tasks" page: pause, resume and stop from the phone. Built, PC side tested, not yet installed or tried on the phone |
| 10. Vision and automation | Partial | Chess, keep-going, screen questions and the phone view follow the window in front; tested with a simulated second screen only |
| 11. 24/7 running | Partial | Crash restart, rotating logs, routines, start-on-login button. Window-only run of 10 min (hidden, 199 state changes): 0 errors, memory 98 to 109 MB, still creeping about 0.3 MB a minute. No long run with voice; no background service |

Installer: `Install Lukas.cmd` (only its check mode has been run; not tried on a clean PC).

### Offline speed, measured 2026-12-28 (i5-1035G1, 16 GB, no GPU)

| Step | Before | Now |
|---|---|---|
| Hearing (about 3 s of speech) | 2.7 s, base | 0.6 s, tiny.en |
| Making the voice, per sentence | 4 to 7 s, PowerShell | 0.06 to 0.19 s, in-process |
| First sound after you stop talking | about 16 s | 3.6 to 7.2 s for questions, 0.8 to 1.5 s for commands and the time |

The target of 5 seconds is met for most questions, not all: the first question after a start, and longer ones, take up to 7 s.

| Model | First sentence (median) | Right answers | RAM |
|---|---|---|---|
| qwen3.5:2b (kept) | 3.0 to 3.4 s | 20 of 20 | 2.4 GB |
| qwen3.5:0.8b (removed) | 1.9 to 2.3 s | 16 of 20, invented the weather | 0.5 GB |
| gemma3:1b (removed) | 0.9 s | 4 of 8, invented facts | 0.9 GB |

Lukas's window: 6 to 8% of one core while shown, 1% minimised.
