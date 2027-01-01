# ROCK 2.0 — Laptop Remote Controller

A local Flask-based remote-control dashboard for controlling a Windows or Linux X11 laptop from another device on the same network.

## Changes in this review

- Scan the terminal QR code to open the LAN login page. The QR code contains only the URL. Enter your password on the phone.
- Use Connected devices to list browser sessions and sign out another session. Restarting the single-process server clears all sessions. Sessions expire after an hour without requests. The visible status page refreshes every three seconds.
- Open the slides in the foreground first. Presentation remote sends F5, Left, Right and Escape to the active window. Optional two-finger pinch advances once after three consecutive touch samples with at least 40 pixels of contraction. Release both fingers to start again. This adapts the AI & DS Lab hold rule without using a webcam.
- RockShare rejects duplicate filenames. Rename the incoming file to keep both copies.

## Platform support

Both platforms have slides, graphs, sessions, notes, files and desktop controls. On Linux use a graphical X11 session with xclip for the clipboard, brightnessctl for backlight changes and pactl for audio. Your account needs permission to use the hardware. Linux screen capture may need scrot or gnome-screenshot. The Windows launcher, VLC, browser and YouTube panels, restart and shutdown remain Windows-only in this branch. Wayland is untested.

## Features

- 🔐 Password-protected web dashboard
- 🖱️ Desktop mouse and keyboard remote
- 📸 Temporary desktop screenshots
- 🎬 VLC controls
- 🌐 Brave browser controls
- 📺 YouTube search and media controls
- 📋 Clipboard transfer
- 📁 Restricted `RockShare` file exchange
- 📝 Notes
- 📊 Laptop status
- 🔆 Brightness and volume controls
- 🚀 Safe allow-listed application launcher

## Public-repository safety

This repository is designed so personal Windows paths and secrets are not committed.

The application reads `GVA_LR_PASSWORD` and `GVA_LR_SECRET_KEY` from environment variables / `.env`. User folders and optional executable locations can also be configured through environment variables.

**Never commit `.env`.** Use `.env.example` as the template.

## Setup

### 1. Clone

```bash
git clone https://github.com/gvaa404/ROCK.git
cd ROCK
```

### 2. Create a virtual environment

Windows:

```bash
python -m venv .venv
.venv\Scripts\activate
```

Linux X11:

```bash
python3 -m venv .venv
source .venv/bin/activate
```

Git Bash:

```bash
python -m venv .venv
source .venv/Scripts/activate
```

### 3. Install dependencies

```bash
pip install -r requirements.txt
```

### 4. Configure secrets

Copy `.env.example` to `.env`:

```bash
cp .env.example .env
```

Set a strong password and a long random Flask secret key.

Example:

```env
GVA_LR_PASSWORD=your-own-strong-password
GVA_LR_SECRET_KEY=your-own-long-random-secret
```

### 5. Optional VLC / Brave configuration

If VLC or Brave is not available through your system `PATH`, set the executable path in `.env`.

You can also customize:

- `ROCK_VIDEO_FOLDER`
- `ROCK_NOTES_FOLDER`
- `ROCK_PROJECT_FOLDER`
- `ROCK_VLC_PATH`
- `ROCK_BRAVE_PATH`

Defaults are generic user folders and do not contain the developer's personal path.

### 6. Run

```bash
python rock.py
```

Then open the displayed local/network address from another device on the same network.

## Security notes

- Keep the application on a trusted network.
- Use a strong password.
- Do not expose the Flask development server directly to the public internet.
- Do not commit `.env`, passwords, tokens, screenshots, personal notes, or local media.
- The file-sharing feature is restricted to the application's `RockShare` directory.
- Application launching uses a fixed allow-list rather than accepting arbitrary executable paths.

## Verification

Run `python -m unittest discover -s tests -v` in the virtual environment. The tests use temporary files, mock desktop input and simulate platform-specific controls. Before release, try a real slideshow, log in from two phones, sign out one of them, and check volume and brightness on each target laptop.

## Project structure

- `rock.py` handles Flask requests and desktop actions.
- `connections.py` tracks active sessions.
- `windows_controls.py` and `linux_controls.py` handle brightness and sound.
- `templates/` contains login and dashboard pages. The additional controls use `static/`.

## License

See [LICENSE](LICENSE).
