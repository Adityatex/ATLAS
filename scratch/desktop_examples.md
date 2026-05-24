# ATLAS Desktop Commands

Desktop automation is routed through `core.tools.desktop_agent.DesktopToolWrapper`.
AutoHotkey v2 is used when installed; simple allowlisted app launches can fall back to direct Windows launch.
App-specific commands are parsed through `core.tools.desktop_apps` and then dispatched to handlers for Spotify, WhatsApp, Notepad, VS Code, Calculator, Settings, and Discord.

Safe examples:

- "Open calculator"
- "Open notepad"
- "Open the terminal"
- "Open Brave browser"
- "Open Discord"
- "Open WhatsApp"
- "Open Valorant"
- "Open Spotify"
- "Play Highest in the Room by Travis Scott"
- "Open Spotify and play something chill"
- "Pause music"
- "Stop music"
- "Skip track"
- "Send 'Hi' to Noel on WhatsApp"
- "Send a WhatsApp message to +919876543210 saying hello"
- "Open Notepad and write Buy milk"
- "Open bluetooth settings"
- "Open Settings"
- "Switch to Notepad"
- "Mute the volume"

- "Unmute the volume"
- "Set volume to 30 percent"
- "Volume up"
- "Press copy"
- "Press save"
- "Launch workflow quick note"

Confirmation-gated examples:

- "Press paste"
- "Press enter"
- "Press alt f4"
- "Create folder named desktop-test"
- "Delete file named scratch/test.txt"
- "Launch workflow <workflow-name>" when the workflow config requires confirmation

Safety checks:

- Apps, hotkeys, workflows, and file roots are allowlisted in `config/settings.yaml`.
- File tasks are constrained to `desktop.safe_file_roots`.
- Risky keystrokes and file writes/deletes return a confirmation prompt before execution.
- WhatsApp contact-name sends use desktop search and require confirmation; phone-number sends use the WhatsApp URI handoff.
- Spotify uses the Web API when `SPOTIFY_CLIENT_ID`, `SPOTIFY_CLIENT_SECRET`, and `SPOTIFY_REFRESH_TOKEN` are configured, then falls back to the desktop UI.
- Every desktop command writes a JSONL record to `data/logs/desktop_actions.jsonl`.

Setup Status:
- [x] AutoHotkey v2 installed (v2.0.11)
- [x] Path configured in `config/settings.yaml`
- [x] Test verified (Notepad launch)

Usage:
To use these commands, speak or type them into ATLAS. For example:
- "ATLAS, open Chrome"
- "Press copy"
- "Launch workflow open browser"
