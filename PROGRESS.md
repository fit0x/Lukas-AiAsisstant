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
| 15 | Privacy, approvals, emergency stop | Partial | Confirmations, password and bank pages hidden, Ctrl+Alt+X, typed text kept out of the log | API key is stored in plain text in `app/config` (not uploaded); stop keys are Windows only |
| 16 | Windows and Linux | Windows only | Tested on Windows 11 | **Linux never run**; some features are Windows only |

## Interface

- Done: navy and cyan theme, glowing animated AI sphere (about 5 ms a frame), larger minimum text size, empty "only Lukas" screen (F2), in-window browser and viewers.
- Partial: the side panels have the new colours but the same layout.

## Known gaps in this review

The project is large and was not audited line by line. The list above covers what was built or exercised.
