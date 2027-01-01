from flask import (
    Flask,
    request,
    jsonify,
    session,
    redirect,
    url_for,
    render_template,
    send_file
)
from dotenv import load_dotenv

import os
from io import BytesIO
import pyperclip
import socket
import subprocess
import shutil
import time
import urllib.parse
import secrets
import hmac
import ctypes

import pyautogui
from connections import Connections

WINDOWS = os.name == "nt"
if WINDOWS:
    import pygetwindow as gw
    import windows_controls as controls
else:
    import linux_controls as controls

connections = Connections()
import yt_dlp

try:
    import psutil
    PSUTIL_AVAILABLE = True
except ImportError:
    PSUTIL_AVAILABLE = False


# =========================================================
# APPLICATION
# =========================================================

# Public-repository safe configuration:
# - Secrets are loaded from environment variables / .env.
# - User-specific folders are configurable and default to generic paths.
# - Do not commit your real .env file.

app = Flask(__name__)



BASE_DIR = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(BASE_DIR, ".env"))

GVA_LR_PASSWORD = os.environ.get("GVA_LR_PASSWORD")
SECRET_KEY = os.environ.get("GVA_LR_SECRET_KEY")
# =========================================================
# CONFIGURATION
# =========================================================

# User-specific locations are configurable through .env.
# No personal Windows paths are stored in this repository.
USER_HOME = os.path.expanduser("~")

VIDEO_FOLDER = os.path.abspath(
    os.path.expanduser(
        os.environ.get(
            "ROCK_VIDEO_FOLDER",
            os.path.join("~", "Videos", "RockVideos")
        )
    )
)

NOTES_FOLDER = os.path.abspath(
    os.path.expanduser(
        os.environ.get(
            "ROCK_NOTES_FOLDER",
            os.path.join("~", "Documents", "RockNotes")
        )
    )
)

ROCK_PROJECT_FOLDER = os.path.abspath(
    os.path.expanduser(
        os.environ.get(
            "ROCK_PROJECT_FOLDER",
            os.path.join("~", "RockProject")
        )
    )
)

# Prefer executables available on PATH. Optional .env overrides are
# supported for systems where VLC/Brave are installed in custom locations.
VLC_PATH = os.environ.get("ROCK_VLC_PATH") or shutil.which("vlc") or ""
BRAVE_PATH = os.environ.get("ROCK_BRAVE_PATH") or shutil.which("brave") or ""

VLC_HOST = os.environ.get("ROCK_VLC_HOST", "127.0.0.1")
VLC_PORT = int(os.environ.get("ROCK_VLC_PORT", "4212"))


# =========================================================
# PASSWORD / SECRET
# =========================================================

GVA_LR_PASSWORD = os.environ.get(
    "GVA_LR_PASSWORD"
)

SECRET_KEY = os.environ.get(
    "GVA_LR_SECRET_KEY"
)


if not GVA_LR_PASSWORD:

    print()
    print("ERROR:")
    print("GVA_LR_PASSWORD is not configured.")
    print()
    print('Git Bash:')
    print('export GVA_LR_PASSWORD="your-password"')
    print()

    raise SystemExit(1)


if not SECRET_KEY:

    print()
    print("ERROR:")
    print("GVA_LR_SECRET_KEY is not configured.")
    print()
    print('Git Bash:')
    print('export GVA_LR_SECRET_KEY="long-random-secret"')
    print()

    raise SystemExit(1)


app.secret_key = SECRET_KEY


app.config.update(

    MAX_CONTENT_LENGTH=100 * 1024 * 1024,
    SESSION_COOKIE_HTTPONLY=True,

    SESSION_COOKIE_SAMESITE="Strict",

    # False because GVA-LR currently uses local HTTP.
    # Change to True if HTTPS is added later.
    SESSION_COOKIE_SECURE=False

)


os.makedirs(
    NOTES_FOLDER,
    exist_ok=True
)


# =========================================================
# LOGIN ATTEMPT TRACKING
# =========================================================

login_attempts = {}


MAX_LOGIN_ATTEMPTS = 5

LOGIN_BLOCK_SECONDS = 30


# =========================================================
# SECURITY HELPERS
# =========================================================

def authenticated():

    return (
        session.get("authenticated") is True
        and connections.touch(session.get("device"))
    )


def check_password(password):

    if not isinstance(
        password,
        str
    ):

        return False

    return hmac.compare_digest(
        password,
        GVA_LR_PASSWORD
    )


def create_csrf_token():

    token = session.get(
        "csrf_token"
    )

    if not token:

        token = secrets.token_hex(32)

        session["csrf_token"] = token

    return token


def valid_csrf():

    expected = session.get(
        "csrf_token"
    )

    supplied = request.headers.get(
        "X-CSRF-Token",
        ""
    )

    if not expected:

        return False

    return hmac.compare_digest(
        expected,
        supplied
    )


def api_security():

    if not authenticated():

        return jsonify({
            "status": "error",
            "message": "Authentication required"
        }), 401

    if request.method in (
        "POST",
        "PUT",
        "PATCH",
        "DELETE"
    ):

        if not valid_csrf():

            return jsonify({
                "status": "error",
                "message": "Invalid security token"
            }), 403

    return None


# =========================================================
# GLOBAL AUTHENTICATION GUARD
# =========================================================

@app.before_request
def require_gva_lr_login():

    # Only the login page and Flask static files are public.
    if request.endpoint in ("login", "static"):
        return None

    if authenticated():
        if not WINDOWS and request.endpoint in {
            "brave_control", "launcher_open", "youtube_search", "youtube_play",
            "youtube_control", "videos", "play_video", "vlc_control"
        }:
            return jsonify(status="error", message="This control requires Windows"), 501
        return None

    # Browser page requests are sent to the login screen.
    if request.method == "GET" and request.accept_mimetypes.accept_html:
        return redirect(url_for("login"))

    # API/direct requests are rejected until login.
    return jsonify({
        "status": "error",
        "message": "Authentication required"
    }), 401


# =========================================================
# SAFE NOTE PATH
# =========================================================

def safe_note_path(filename):

    if not isinstance(
        filename,
        str
    ):

        return None


    filename = filename.strip()


    if not filename:

        return None


    filename = os.path.basename(
        filename
    )


    if not filename.lower().endswith(
        ".txt"
    ):

        filename += ".txt"


    full_path = os.path.abspath(
        os.path.join(
            NOTES_FOLDER,
            filename
        )
    )


    root = os.path.abspath(
        NOTES_FOLDER
    )


    try:

        if (
            os.path.commonpath(
                [root, full_path]
            )
            != root
        ):

            return None

    except ValueError:

        return None


    return full_path



# =========================================================
# ROCK SHARE CONFIG
# =========================================================

ROCK_SHARE_FOLDER = os.path.join(os.path.expanduser("~"), "RockShare")
os.makedirs(ROCK_SHARE_FOLDER, exist_ok=True)


def safe_share_path(relative_path=""):
    relative_path = (relative_path or "").replace("\\", "/").lstrip("/")
    root = os.path.abspath(ROCK_SHARE_FOLDER)
    target = os.path.abspath(os.path.join(root, relative_path))
    try:
        if os.path.commonpath([root, target]) != root:
            return None
        expected = os.path.normpath(os.path.join(os.path.realpath(root), os.path.relpath(target, root)))
        if os.path.normcase(os.path.realpath(target)) != os.path.normcase(expected):
            return None
    except ValueError:
        return None
    return target


def share_relative_path(full_path):
    return os.path.relpath(full_path, ROCK_SHARE_FOLDER).replace("\\", "/")


# =========================================================
# VLC HELPER
# =========================================================

def vlc_command(command):

    try:

        with socket.create_connection(

            (
                VLC_HOST,
                VLC_PORT
            ),

            timeout=0.5

        ) as connection:

            connection.sendall(
                (
                    command + "\n"
                ).encode()
            )


        return True


    except Exception as error:

        print(
            "VLC:",
            error
        )

        return False


# =========================================================
# BRAVE WINDOW HELPER
# =========================================================

def focus_brave():

    try:

        windows = gw.getAllWindows()


        for window in windows:

            title = (
                window.title
                or ""
            ).lower()


            if "brave" in title:

                try:

                    if window.isMinimized:

                        window.restore()

                        time.sleep(0.05)


                    window.activate()

                    time.sleep(0.08)

                    return True


                except Exception as error:

                    print(
                        "Window activation:",
                        error
                    )


        return False


    except Exception as error:

        print(
            "Brave focus:",
            error
        )

        return False


# =========================================================
# OPEN BRAVE URL
# =========================================================

def open_brave_url(url):

    if not BRAVE_PATH or not os.path.isfile(BRAVE_PATH):
        return False


    subprocess.Popen([
        BRAVE_PATH,
        "--new-window",
        url
    ])


    return True


# =========================================================
# NAVIGATE BRAVE WITHOUT CREATING AN EXTRA TAB
# =========================================================

def navigate_brave_url(url):

    # If Brave is already open, reuse the current tab.
    # This avoids the extra blank/new tab that can appear when
    # repeatedly launching brave.exe with a URL.
    if focus_brave():

        pyautogui.hotkey("ctrl", "l")
        time.sleep(0.05)
        pyautogui.write(url, interval=0.001)
        pyautogui.press("enter")

        return True

    # Brave is not running: start it directly with the URL.
    return open_brave_url(url)


# =========================================================
# LOGIN PAGE
# =========================================================




# =========================================================
# LOGIN
# =========================================================

@app.route(
    "/login",
    methods=[
        "GET",
        "POST"
    ]
)
def login():

    if authenticated():

        return redirect(
            url_for("home")
        )


    error = None


    if request.method == "POST":

        ip = request.remote_addr or "unknown"

        now = time.time()


        data = login_attempts.get(
            ip,
            {
                "count": 0,
                "blocked_until": 0
            }
        )


        if now < data["blocked_until"]:

            remaining = int(
                data["blocked_until"]
                - now
            )


            error = (
                "Too many attempts. "
                f"Try again in {remaining} seconds."
            )


            return render_template(
                "login.html",
                error=error
            )


        password = request.form.get(
            "password",
            ""
        )


        if check_password(
            password
        ):

            login_attempts.pop(
                ip,
                None
            )


            session.clear()

            session["authenticated"] = True
            session["device"] = connections.create(ip)

            session["csrf_token"] = (
                secrets.token_hex(32)
            )


            return redirect(
                url_for("home")
            )


        data["count"] += 1


        if (
            data["count"]
            >= MAX_LOGIN_ATTEMPTS
        ):

            data["count"] = 0

            data["blocked_until"] = (
                now
                + LOGIN_BLOCK_SECONDS
            )


        login_attempts[ip] = data

        error = "Incorrect password"


    return render_template(
        "login.html",
        error=error
    )


# =========================================================
# LOGOUT
# =========================================================

@app.route(
    "/logout",
    methods=["POST"]
)
def logout():

    security = api_security()

    if security:

        return security


    connections.remove(session.get("device"))
    session.clear()


    return jsonify({
        "status": "success",
        "message": "Logged out"
    })


# =========================================================
# MAIN PAGE
# =========================================================

@app.post("/devices")
def devices():
    security = api_security()
    if security:
        return security
    current = session["device"]
    data = request.get_json(silent=True)
    if isinstance(data, dict) and "remove" in data:
        key = data["remove"]
        if not isinstance(key, str) or key == current:
            return jsonify(status="error", message="Use logout for this device"), 400
        connections.remove(key)
    return jsonify(status="success", devices=connections.devices(current))


@app.route("/")
def home():

    if not authenticated():

        return redirect(
            url_for("login")
        )


    csrf = create_csrf_token()


    return render_template(
        "dashboard.html",
        windows=WINDOWS, csrf=csrf
    )


# =========================================================
# MAIN HTML
# =========================================================




# =========================================================
# DISPLAY / VOLUME HELPERS
# =========================================================

# =========================================================
# DISPLAY / VOLUME CONTROL
# =========================================================

@app.route(
    "/device-control",
    methods=["POST"]
)
def device_control():

    security = api_security()

    if security:

        return security

    data = request.get_json() or {}

    action = data.get(
        "action"
    )

    try:

        if action == "status":

            try:
                brightness = controls.get_brightness()
            except Exception:
                app.logger.warning("Brightness control unavailable")
                brightness = None
            try:
                volume, muted = controls.get_system_volume()
            except Exception:
                app.logger.warning("Volume control unavailable")
                volume = muted = None

            return jsonify({
                "status": "success",
                "brightness": brightness,
                "volume": volume,
                "muted": muted
            })


        if action == "brightness":

            value = int(
                data.get(
                    "value",
                    50
                )
            )

            value = controls.set_brightness_value(
                value
            )

            return jsonify({
                "status": "success",
                "message":
                    f"Brightness {value}%",
                "brightness": value
            })


        if action == "volume":

            value = int(
                data.get(
                    "value",
                    50
                )
            )

            value = controls.set_system_volume_value(
                value
            )

            return jsonify({
                "status": "success",
                "message":
                    f"Volume {value}%",
                "volume": value
            })


        if action == "mute":

            new_muted = controls.toggle_system_mute()

            return jsonify({
                "status": "success",
                "message":
                    "System audio muted"
                    if new_muted
                    else
                    "System audio unmuted",
                "muted": new_muted
            })


        return jsonify({
            "status": "error",
            "message":
                "Invalid device action"
        }), 400


    except (
        TypeError,
        ValueError
    ):

        return jsonify({
            "status": "error",
            "message":
                "Invalid value"
        }), 400


    except Exception as error:

        print(
            "Device control:",
            error
        )

        return jsonify({
            "status": "error",
            "message": str(error)
        }), 500


# =========================================================
# SYSTEM CONTROL
# =========================================================

@app.route(
    "/system-control",
    methods=["POST"]
)
def system_control():

    security = api_security()

    if security:

        return security


    data = request.get_json() or {}

    action = data.get(
        "action"
    )


    # -----------------------------------------------------
    # LOCK
    # -----------------------------------------------------

    if action == "lock":

        try:

            if WINDOWS:
                ctypes.windll.user32.LockWorkStation()
            else:
                subprocess.run(["loginctl", "lock-session"], check=True, timeout=5)


            return jsonify({
                "status": "success",
                "message": "Laptop locked"
            })


        except Exception as error:

            print(
                "Lock error:",
                error
            )


            return jsonify({
                "status": "error",
                "message": "Could not lock laptop"
            }), 500


    # -----------------------------------------------------
    # RESTART / SHUTDOWN REQUIRE PASSWORD AGAIN
    # -----------------------------------------------------

    if action in (
        "restart",
        "shutdown"
    ):

        password = data.get(
            "password",
            ""
        )


        if not check_password(
            password
        ):

            return jsonify({
                "status": "error",
                "message": "Incorrect password"
            }), 403


        if not WINDOWS:
            return jsonify(status="error", message="Power controls require Windows"), 501

        if action == "restart":

            subprocess.Popen([
                "shutdown",
                "/r",
                "/t",
                "0"
            ])


            return jsonify({
                "status": "success",
                "message": "Restarting laptop..."
            })


        subprocess.Popen([
            "shutdown",
            "/s",
            "/t",
            "0"
        ])


        return jsonify({
            "status": "success",
            "message": "Shutting down laptop..."
        })


    return jsonify({
        "status": "error",
        "message": "Invalid system action"
    }), 400


# =========================================================
# VIDEO LIST
# =========================================================

@app.route("/videos")
def videos():

    if not authenticated():

        return jsonify({
            "status": "error",
            "message": "Authentication required"
        }), 401


    result = []


    try:

        for filename in os.listdir(
            VIDEO_FOLDER
        ):

            if filename.lower().endswith(
                (
                    ".mp4",
                    ".mkv",
                    ".avi",
                    ".mov",
                    ".webm"
                )
            ):

                result.append(
                    filename
                )


        result.sort()


        return jsonify(
            result
        )


    except Exception as error:

        print(
            "Videos:",
            error
        )


        return jsonify([])


# =========================================================
# PLAY VIDEO
# =========================================================

@app.route(
    "/play-video",
    methods=["POST"]
)
def play_video():

    security = api_security()

    if security:

        return security


    data = request.get_json() or {}

    filename = data.get(
        "filename",
        ""
    )


    filename = os.path.basename(
        filename
    )


    path = os.path.abspath(
        os.path.join(
            VIDEO_FOLDER,
            filename
        )
    )


    root = os.path.abspath(
        VIDEO_FOLDER
    )


    try:

        if (
            os.path.commonpath(
                [root, path]
            )
            != root
        ):

            raise ValueError(
                "Invalid path"
            )

    except ValueError:

        return jsonify({
            "status": "error",
            "message": "Invalid video path"
        }), 400


    if not os.path.isfile(
        path
    ):

        return jsonify({
            "status": "error",
            "message": "Video not found"
        }), 404


    subprocess.run(

        [
            "taskkill",
            "/F",
            "/IM",
            "vlc.exe"
        ],

        stdout=subprocess.DEVNULL,

        stderr=subprocess.DEVNULL

    )


    time.sleep(0.2)


    subprocess.Popen([

        VLC_PATH,

        "--extraintf=rc",

        "--rc-host=127.0.0.1:4212",

        path

    ])


    return jsonify({
        "status": "success",
        "message": "Playing " + filename
    })


# =========================================================
# VLC CONTROL
# =========================================================

@app.route(
    "/vlc-control",
    methods=["POST"]
)
def vlc_control():

    security = api_security()

    if security:

        return security


    data = request.get_json() or {}

    action = data.get(
        "action"
    )


    if action == "pause":

        success = vlc_command(
            "pause"
        )


    elif action == "fullscreen":

        success = vlc_command(
            "fullscreen"
        )


    elif action == "seek":

        try:

            value = int(
                data.get(
                    "value",
                    0
                )
            )

        except (
            TypeError,
            ValueError
        ):

            return jsonify({
                "status": "error",
                "message": "Invalid seek"
            }), 400


        value = max(
            0,
            min(
                100,
                value
            )
        )


        success = vlc_command(
            f"seek {value}%"
        )


    elif action == "volume":

        try:

            value = int(
                data.get(
                    "value",
                    50
                )
            )

        except (
            TypeError,
            ValueError
        ):

            return jsonify({
                "status": "error",
                "message": "Invalid volume"
            }), 400


        value = max(
            0,
            min(
                100,
                value
            )
        )


        vlc_value = int(
            value
            * 256
            / 100
        )


        success = vlc_command(
            f"volume {vlc_value}"
        )


    elif action == "close":

        subprocess.run(

            [
                "taskkill",
                "/F",
                "/IM",
                "vlc.exe"
            ],

            stdout=subprocess.DEVNULL,

            stderr=subprocess.DEVNULL

        )


        return jsonify({
            "status": "success",
            "message": "VLC closed"
        })


    else:

        return jsonify({
            "status": "error",
            "message": "Invalid VLC action"
        }), 400


    if not success:

        return jsonify({
            "status": "error",
            "message": "VLC not responding"
        }), 503


    return jsonify({
        "status": "success",
        "message": "Command sent"
    })


# =========================================================
# NOTES LIST
# =========================================================

@app.route("/notes")
def notes():

    if not authenticated():

        return jsonify({
            "status": "error",
            "message": "Authentication required"
        }), 401


    result = []


    try:

        for filename in os.listdir(
            NOTES_FOLDER
        ):

            if filename.lower().endswith(
                ".txt"
            ):

                result.append(
                    filename
                )


        result.sort()


        return jsonify(
            result
        )


    except Exception:

        return jsonify([])


# =========================================================
# READ NOTE
# =========================================================

@app.route(
    "/note/read",
    methods=["POST"]
)
def note_read():

    security = api_security()

    if security:

        return security


    data = request.get_json() or {}


    path = safe_note_path(
        data.get(
            "filename",
            ""
        )
    )


    if (
        not path
        or
        not os.path.isfile(path)
    ):

        return jsonify({
            "status": "error",
            "message": "Note not found"
        }), 404


    with open(
        path,
        "r",
        encoding="utf-8"
    ) as file:

        text = file.read()


    return jsonify({

        "status": "success",

        "filename":
            os.path.basename(
                path
            ),

        "text":
            text

    })


# =========================================================
# SAVE NOTE
# =========================================================

@app.route(
    "/note/save",
    methods=["POST"]
)
def note_save():

    security = api_security()

    if security:

        return security


    data = request.get_json() or {}


    path = safe_note_path(
        data.get(
            "filename",
            ""
        )
    )


    if not path:

        return jsonify({
            "status": "error",
            "message": "Invalid filename"
        }), 400


    text = data.get(
        "text",
        ""
    )


    if not isinstance(
        text,
        str
    ):

        return jsonify({
            "status": "error",
            "message": "Invalid text"
        }), 400


    with open(
        path,
        "w",
        encoding="utf-8"
    ) as file:

        file.write(
            text
        )


    return jsonify({

        "status": "success",

        "message": "Saved",

        "filename":
            os.path.basename(
                path
            )

    })


# =========================================================
# OPEN NOTE
# =========================================================

@app.route(
    "/note/open",
    methods=["POST"]
)
def note_open():

    security = api_security()

    if security:

        return security


    data = request.get_json() or {}


    path = safe_note_path(
        data.get(
            "filename",
            ""
        )
    )


    if (
        not path
        or
        not os.path.isfile(path)
    ):

        return jsonify({
            "status": "error",
            "message": "Save the note first"
        }), 404


    subprocess.Popen([
        "notepad.exe" if WINDOWS else "xdg-open",
        path
    ])


    return jsonify({
        "status": "success",
        "message": "Opened in the text editor"
    })


# =========================================================
# DELETE NOTE
# =========================================================

@app.route(
    "/note/delete",
    methods=["POST"]
)
def note_delete():

    security = api_security()

    if security:

        return security


    data = request.get_json() or {}


    path = safe_note_path(
        data.get(
            "filename",
            ""
        )
    )


    if (
        not path
        or
        not os.path.isfile(path)
    ):

        return jsonify({
            "status": "error",
            "message": "Note not found"
        }), 404


    os.remove(
        path
    )


    return jsonify({
        "status": "success",
        "message": "Deleted"
    })


# =========================================================
# BRAVE CONTROL
# =========================================================

@app.route(
    "/brave-control",
    methods=["POST"]
)
def brave_control():

    security = api_security()

    if security:

        return security


    data = request.get_json() or {}

    action = data.get(
        "action"
    )


    # -----------------------------------------------------
    # OPEN
    # -----------------------------------------------------

    if action == "open":

        subprocess.Popen([
            BRAVE_PATH
        ])


        return jsonify({
            "status": "success",
            "message": "Brave opened"
        })


    # -----------------------------------------------------
    # SEARCH / URL
    # -----------------------------------------------------

    if action == "go":

        value = data.get(
            "value",
            ""
        ).strip()


        if not value:

            return jsonify({
                "status": "error",
                "message": "Enter search or URL"
            }), 400


        if (
            "." in value
            and
            " " not in value
        ):

            if not value.startswith(
                (
                    "http://",
                    "https://"
                )
            ):

                value = (
                    "https://"
                    + value
                )


            target = value


        else:

            target = (
                "https://www.google.com/search?q="
                + urllib.parse.quote_plus(
                    value
                )
            )


        if not navigate_brave_url(
            target
        ):

            return jsonify({
                "status": "error",
                "message": "Brave not found"
            }), 500


        return jsonify({
            "status": "success",
            "message": "Opened"
        })


    # -----------------------------------------------------
    # NEW TAB
    # -----------------------------------------------------

    if action == "new_tab":

        subprocess.Popen([

            BRAVE_PATH,

            "--new-tab",

            "brave://newtab"

        ])


        return jsonify({
            "status": "success",
            "message": "New tab opened"
        })


    # -----------------------------------------------------
    # CLOSE BRAVE
    # -----------------------------------------------------

    if action == "close_brave":

        subprocess.run(

            [
                "taskkill",
                "/F",
                "/IM",
                "brave.exe"
            ],

            stdout=subprocess.DEVNULL,

            stderr=subprocess.DEVNULL

        )


        return jsonify({
            "status": "success",
            "message": "Brave closed"
        })


    # -----------------------------------------------------
    # FOCUS REQUIRED
    # -----------------------------------------------------

    if not focus_brave():

        return jsonify({
            "status": "error",
            "message": "Brave window not found"
        }), 404


    # -----------------------------------------------------
    # TOUCHPAD / MOUSE / TEXT
    # -----------------------------------------------------

    if action == "mouse_move":

        try:
            dx = int(data.get("dx", 0))
            dy = int(data.get("dy", 0))
        except (TypeError, ValueError):
            return jsonify({
                "status": "error",
                "message": "Invalid mouse movement"
            }), 400

        # Limit each request so a bad phone event cannot throw
        # the pointer an extreme distance.
        dx = max(-300, min(300, dx))
        dy = max(-300, min(300, dy))

        pyautogui.moveRel(dx, dy, duration=0)

        return jsonify({
            "status": "success",
            "message": "Mouse moved"
        })


    if action == "left_click":

        pyautogui.click()

        return jsonify({
            "status": "success",
            "message": "Clicked"
        })


    if action == "right_click":

        pyautogui.rightClick()

        return jsonify({
            "status": "success",
            "message": "Right clicked"
        })


    if action == "type_text":

        value = str(data.get("value", ""))

        if not value:
            return jsonify({
                "status": "error",
                "message": "Enter text"
            }), 400

        if len(value) > 500:
            return jsonify({
                "status": "error",
                "message": "Text is too long"
            }), 400

        pyautogui.write(value, interval=0.01)

        return jsonify({
            "status": "success",
            "message": "Text typed"
        })


    commands = {

        "back":
            lambda:
            pyautogui.hotkey(
                "alt",
                "left"
            ),

        "forward":
            lambda:
            pyautogui.hotkey(
                "alt",
                "right"
            ),

        "refresh":
            lambda:
            pyautogui.hotkey(
                "ctrl",
                "r"
            ),

        "scroll_up":
            lambda:
            pyautogui.scroll(
                5
            ),

        "scroll_down":
            lambda:
            pyautogui.scroll(
                -5
            ),

        "page_up":
            lambda:
            pyautogui.press(
                "pageup"
            ),

        "page_down":
            lambda:
            pyautogui.press(
                "pagedown"
            ),

        "top":
            lambda:
            pyautogui.hotkey(
                "ctrl",
                "home"
            ),

        "bottom":
            lambda:
            pyautogui.hotkey(
                "ctrl",
                "end"
            ),

        "zoom_in":
            lambda:
            pyautogui.hotkey(
                "ctrl",
                "+"
            ),

        "zoom_out":
            lambda:
            pyautogui.hotkey(
                "ctrl",
                "-"
            ),

        "zoom_reset":
            lambda:
            pyautogui.hotkey(
                "ctrl",
                "0"
            ),

        "next_tab":
            lambda:
            pyautogui.hotkey(
                "ctrl",
                "tab"
            ),

        "previous_tab":
            lambda:
            pyautogui.hotkey(
                "ctrl",
                "shift",
                "tab"
            ),

        "close_tab":
            lambda:
            pyautogui.hotkey(
                "ctrl",
                "w"
            ),

        "media_play":
            lambda:
            pyautogui.press(
                "space"
            ),

        "media_back":
            lambda:
            pyautogui.press(
                "left"
            ),

        "media_forward":
            lambda:
            pyautogui.press(
                "right"
            ),

        "media_mute":
            lambda:
            pyautogui.press(
                "m"
            ),

        "media_fullscreen":
            lambda:
            pyautogui.press(
                "f"
            )

    }


    command = commands.get(
        action
    )


    if not command:

        return jsonify({
            "status": "error",
            "message": "Invalid Brave action"
        }), 400


    command()


    return jsonify({
        "status": "success",
        "message": "Command sent"
    })







# =========================================================
# QUICK LAUNCHER
# =========================================================

@app.route(
    "/launcher/open",
    methods=["POST"]
)
def launcher_open():

    security = api_security()

    if security:
        return security

    app_name = (
        (request.get_json() or {})
        .get("app", "")
    )

    # Fixed allow-list only. The phone cannot send an arbitrary
    # command or executable path to this endpoint.
    try:



        if app_name == "calculator":

            subprocess.Popen(
                ["calc.exe"]
            )

            message = "Calculator opened"


        elif app_name == "explorer":

            subprocess.Popen(
                ["explorer.exe"]
            )

            message = "File Explorer opened"


        elif app_name == "rock_folder":

            rock_folder = ROCK_PROJECT_FOLDER

            if not os.path.isdir(
                rock_folder
            ):
                return jsonify({
                    "status": "error",
                    "message": "Rocky project folder was not found"
                }), 404

            subprocess.Popen(
                [
                    "explorer.exe",
                    rock_folder
                ]
            )

            message = "Rocky project folder opened"


        elif app_name == "vscode":

            # 'code' works when VS Code added itself to PATH.
            code_path = shutil.which(
                "code"
            )

            if code_path:

                subprocess.Popen(
                    [
                        code_path,
                        ROCK_PROJECT_FOLDER
                    ]
                )

            else:

                possible_code = os.path.join(
                    os.environ.get(
                        "LOCALAPPDATA",
                        ""
                    ),
                    "Programs",
                    "Microsoft VS Code",
                    "Code.exe"
                )

                if not os.path.isfile(
                    possible_code
                ):
                    return jsonify({
                        "status": "error",
                        "message": "VS Code was not found"
                    }), 404

                subprocess.Popen(
                    [
                        possible_code,
                        ROCK_PROJECT_FOLDER
                    ]
                )

            message = "VS Code opened with Rocky"


        elif app_name == "gitbash":

            candidates = [
                os.path.join(
                    os.environ.get(
                        "ProgramFiles",
                        r"C:\Program Files"
                    ),
                    "Git",
                    "git-bash.exe"
                ),
                os.path.join(
                    os.environ.get(
                        "LOCALAPPDATA",
                        ""
                    ),
                    "Programs",
                    "Git",
                    "git-bash.exe"
                )
            ]

            git_bash = next(
                (
                    path
                    for path in candidates
                    if os.path.isfile(path)
                ),
                None
            )

            if not git_bash:

                return jsonify({
                    "status": "error",
                    "message": "Git Bash was not found"
                }), 404

            subprocess.Popen(
                [
                    git_bash,
                    "--cd="
                    + os.path.join(
                        home,
                        "Desktop",
                        "rocky"
                    )
                ]
            )

            message = "Git Bash opened in Rocky"



        else:

            return jsonify({
                "status": "error",
                "message": "Unknown launcher item"
            }), 400


        return jsonify({
            "status": "success",
            "message": message
        })


    except Exception as error:

        print(
            "Quick launcher:",
            error
        )

        return jsonify({
            "status": "error",
            "message": "Could not open application"
        }), 500


# =========================================================
# DESKTOP REMOTE
# =========================================================


@app.route(
    "/desktop/screenshot",
    methods=["POST"]
)
def desktop_screenshot():

    security = api_security()

    if security:
        return security

    try:

        # Capture directly into memory. No screenshot file is created.
        screenshot = pyautogui.screenshot()

        # PyAutoGUI screenshots do not include the Windows cursor.
        # Draw a high-visibility cursor marker into the in-memory image.
        try:
            from PIL import ImageDraw

            mouse_x, mouse_y = pyautogui.position()

            draw = ImageDraw.Draw(screenshot)

            radius = 10

            draw.ellipse(
                (
                    mouse_x - radius,
                    mouse_y - radius,
                    mouse_x + radius,
                    mouse_y + radius
                ),
                fill="white",
                outline="black",
                width=3
            )

            draw.line(
                (
                    mouse_x - 16,
                    mouse_y,
                    mouse_x + 16,
                    mouse_y
                ),
                fill="black",
                width=2
            )

            draw.line(
                (
                    mouse_x,
                    mouse_y - 16,
                    mouse_x,
                    mouse_y + 16
                ),
                fill="black",
                width=2
            )

        except Exception as cursor_error:
            print(
                "Cursor marker:",
                cursor_error
            )

        # Reduce resolution before transfer to keep CPU/network/battery use low.
        max_width = 1280

        if screenshot.width > max_width:

            ratio = (
                max_width
                / screenshot.width
            )

            new_height = max(
                1,
                int(
                    screenshot.height
                    * ratio
                )
            )

            screenshot = screenshot.resize(
                (
                    max_width,
                    new_height
                )
            )

        image_buffer = BytesIO()

        screenshot.convert(
            "RGB"
        ).save(
            image_buffer,
            format="JPEG",
            quality=65,
            optimize=True
        )

        image_buffer.seek(0)

        response = send_file(
            image_buffer,
            mimetype="image/jpeg",
            download_name="rock-screen.jpg"
        )

        # Prevent browsers/proxies from keeping old desktop screenshots.
        response.headers[
            "Cache-Control"
        ] = (
            "no-store, no-cache, "
            "must-revalidate, max-age=0"
        )

        response.headers[
            "Pragma"
        ] = "no-cache"

        return response

    except Exception as error:

        print(
            "Screenshot:",
            error
        )

        return jsonify({
            "status": "error",
            "message": "Could not capture screen"
        }), 500


@app.route(
    "/desktop/move",
    methods=["POST"]
)
def desktop_move():

    security = api_security()

    if security:
        return security

    data = request.get_json() or {}

    try:
        dx = int(data.get("dx", 0))
        dy = int(data.get("dy", 0))
    except (TypeError, ValueError):
        return jsonify({
            "status": "error",
            "message": "Invalid movement"
        }), 400

    # Limit each request so malformed input cannot throw
    # the pointer wildly across the desktop.
    dx = max(-250, min(250, dx))
    dy = max(-250, min(250, dy))

    pyautogui.moveRel(
        dx,
        dy,
        duration=0
    )

    return jsonify({
        "status": "success"
    })


@app.route(
    "/desktop/mouse",
    methods=["POST"]
)
def desktop_mouse():

    security = api_security()

    if security:
        return security

    action = (
        (request.get_json() or {})
        .get("action", "")
    )

    if action == "left_click":
        pyautogui.click()

    elif action == "right_click":
        pyautogui.rightClick()

    elif action == "double_click":
        pyautogui.doubleClick(
            interval=0.12
        )

    elif action == "scroll_up":
        pyautogui.scroll(5)

    elif action == "scroll_down":
        pyautogui.scroll(-5)

    else:
        return jsonify({
            "status": "error",
            "message": "Invalid mouse action"
        }), 400

    return jsonify({
        "status": "success",
        "message": "Done"
    })


@app.route(
    "/desktop/type",
    methods=["POST"]
)
def desktop_type():

    security = api_security()

    if security:
        return security

    value = (
        (request.get_json() or {})
        .get("text", "")
    )

    if not isinstance(value, str):
        return jsonify({
            "status": "error",
            "message": "Invalid text"
        }), 400

    if len(value) > 10000:
        return jsonify({
            "status": "error",
            "message": "Text is too long"
        }), 413

    # Clipboard paste handles Unicode text more reliably than
    # pyautogui.write on Windows.
    try:
        old_clipboard = pyperclip.paste()
    except Exception:
        old_clipboard = None

    try:
        pyperclip.copy(value)
        pyautogui.hotkey(
            "ctrl",
            "v"
        )

        return jsonify({
            "status": "success",
            "message": "Typed on laptop"
        })

    finally:
        if old_clipboard is not None:
            try:
                time.sleep(0.05)
                pyperclip.copy(
                    old_clipboard
                )
            except Exception:
                pass


@app.route(
    "/desktop/key",
    methods=["POST"]
)
def desktop_key():

    security = api_security()

    if security:
        return security

    key = (
        (request.get_json() or {})
        .get("key", "")
    )

    allowed = {
        "enter",
        "escape",
        "tab",
        "backspace",
        "f5",
        "up",
        "down",
        "left",
        "right"
    }

    if key not in allowed:
        return jsonify({
            "status": "error",
            "message": "Invalid key"
        }), 400

    pyautogui.press(
        key
    )

    return jsonify({
        "status": "success"
    })


@app.route(
    "/desktop/shortcut",
    methods=["POST"]
)
def desktop_shortcut():

    security = api_security()

    if security:
        return security

    action = (
        (request.get_json() or {})
        .get("action", "")
    )

    if action == "copy":
        pyautogui.hotkey(
            "ctrl",
            "c"
        )

    elif action == "paste":
        pyautogui.hotkey(
            "ctrl",
            "v"
        )

    elif action == "select_all":
        pyautogui.hotkey(
            "ctrl",
            "a"
        )

    elif action == "undo":
        pyautogui.hotkey(
            "ctrl",
            "z"
        )

    elif action == "alt_tab":
        pyautogui.hotkey(
            "alt",
            "tab"
        )

    elif action == "desktop":
        pyautogui.hotkey(
            "win",
            "d"
        )

    elif action == "task_manager":
        pyautogui.hotkey(
            "ctrl",
            "shift",
            "esc"
        )

    else:
        return jsonify({
            "status": "error",
            "message": "Invalid shortcut"
        }), 400

    return jsonify({
        "status": "success"
    })


# =========================================================
# LAPTOP STATUS
# =========================================================

@app.route(
    "/system/status",
    methods=["POST"]
)
def system_status():

    security = api_security()

    if security:
        return security

    if not PSUTIL_AVAILABLE:
        return jsonify({
            "status": "error",
            "message": "Install psutil: python -m pip install psutil"
        }), 500

    try:

        battery_info = psutil.sensors_battery()

        if battery_info is None:
            battery = {
                "available": False,
                "percent": 0,
                "charging": False
            }
        else:
            battery = {
                "available": True,
                "percent": round(battery_info.percent),
                "charging": bool(battery_info.power_plugged)
            }

        cpu_percent = round(
            psutil.cpu_percent(interval=0.15),
            1
        )

        memory = psutil.virtual_memory()

        ram = {
            "percent": round(memory.percent, 1),
            "used_gb": round(
                memory.used / (1024 ** 3),
                1
            ),
            "total_gb": round(
                memory.total / (1024 ** 3),
                1
            )
        }

        system_drive = (
            os.environ.get("SystemDrive", "C:")
            + os.sep
        )

        disk_usage = psutil.disk_usage(
            system_drive if WINDOWS else "/"
        )

        disk = {
            "percent": round(disk_usage.percent, 1),
            "free_gb": round(
                disk_usage.free / (1024 ** 3),
                1
            )
        }

        hostname = socket.gethostname()

        # Determine the local IP used for outbound/local-network traffic
        # without sending application data.
        local_ip = "Unavailable"

        try:
            probe = socket.socket(
                socket.AF_INET,
                socket.SOCK_DGRAM
            )

            probe.connect(
                ("8.8.8.8", 80)
            )

            local_ip = probe.getsockname()[0]

            probe.close()

        except Exception:
            try:
                local_ip = socket.gethostbyname(
                    hostname
                )
            except Exception:
                pass

        uptime_seconds = max(
            0,
            int(time.time() - psutil.boot_time())
        )

        days, remainder = divmod(
            uptime_seconds,
            86400
        )

        hours, remainder = divmod(
            remainder,
            3600
        )

        minutes, _ = divmod(
            remainder,
            60
        )

        uptime_parts = []

        if days:
            uptime_parts.append(
                f"{days}d"
            )

        if hours or days:
            uptime_parts.append(
                f"{hours}h"
            )

        uptime_parts.append(
            f"{minutes}m"
        )

        return jsonify({
            "status": "success",
            "battery": battery,
            "cpu_percent": cpu_percent,
            "ram": ram,
            "disk": disk,
            "hostname": hostname,
            "ip": local_ip,
            "uptime": " ".join(uptime_parts)
        })

    except Exception as error:

        print(
            "System status:",
            error
        )

        return jsonify({
            "status": "error",
            "message": "Could not read laptop status"
        }), 500


# =========================================================
# ROCK FILES
# =========================================================

@app.route("/files/list", methods=["POST"])
def files_list():
    security = api_security()
    if security:
        return security

    data = request.get_json() or {}
    relative = data.get("path", "")
    folder = safe_share_path(relative)

    if folder is None or not os.path.isdir(folder):
        return jsonify({"status": "error", "message": "Invalid folder"}), 400

    try:
        items = []
        for name in sorted(os.listdir(folder), key=str.lower):
            full = os.path.join(folder, name)
            items.append({
                "name": name,
                "path": share_relative_path(full),
                "type": "folder" if os.path.isdir(full) else "file"
            })

        current = "" if os.path.abspath(folder) == os.path.abspath(ROCK_SHARE_FOLDER) else share_relative_path(folder)
        return jsonify({"status": "success", "path": current, "items": items})
    except Exception as error:
        print("Files list:", error)
        return jsonify({"status": "error", "message": "Could not list files"}), 500


@app.errorhandler(413)
def too_large(error):
    return jsonify(status="error", message="Upload exceeds 100 MB request limit"), 413


@app.route("/files/upload", methods=["POST"])
def files_upload():
    security = api_security()
    if security:
        return security

    upload = request.files.get("file")
    relative = request.form.get("path", "")
    folder = safe_share_path(relative)

    if folder is None or not os.path.isdir(folder) or upload is None or not upload.filename:
        return jsonify({"status": "error", "message": "Invalid upload"}), 400

    if request.content_length and request.content_length > 100 * 1024 * 1024:
        return jsonify({"status": "error", "message": "File is larger than 100 MB"}), 413

    filename = os.path.basename(upload.filename.replace("\\", "/"))
    if filename in ("", ".", ".."):
        return jsonify({"status": "error", "message": "Invalid filename"}), 400

    destination = safe_share_path(os.path.join(relative, filename))
    if destination is None:
        return jsonify({"status": "error", "message": "Invalid filename"}), 400

    try:
        with open(destination, "xb") as output:
            try:
                upload.save(output)
            except Exception:
                output.close()
                os.remove(destination)
                raise
        return jsonify({"status": "success", "message": "Uploaded to laptop"})
    except FileExistsError:
        return jsonify(status="error", message="Name already in use. Rename the file and try again."), 409
    except Exception as error:
        print("File upload:", error)
        return jsonify({"status": "error", "message": "Upload failed"}), 500


@app.route("/files/download", methods=["GET"])
def files_download():
    security = api_security()
    if security:
        return security

    full = safe_share_path(request.args.get("path", ""))
    if full is None or not os.path.isfile(full):
        return "File not found", 404

    return send_file(full, as_attachment=True, download_name=os.path.basename(full))


@app.route("/files/mkdir", methods=["POST"])
def files_mkdir():
    security = api_security()
    if security:
        return security

    data = request.get_json() or {}
    relative = data.get("path", "")
    name = str(data.get("name", "")).strip()

    if not name or name in (".", "..") or "/" in name or "\\" in name:
        return jsonify({"status": "error", "message": "Invalid folder name"}), 400

    target = safe_share_path(os.path.join(relative, name))
    if target is None:
        return jsonify({"status": "error", "message": "Invalid folder"}), 400

    try:
        os.mkdir(target)
        return jsonify({"status": "success", "message": "Folder created"})
    except FileExistsError:
        return jsonify({"status": "error", "message": "That name already exists"}), 409
    except Exception as error:
        print("Create folder:", error)
        return jsonify({"status": "error", "message": "Could not create folder"}), 500


@app.route("/files/rename", methods=["POST"])
def files_rename():
    security = api_security()
    if security:
        return security

    data = request.get_json() or {}
    old_full = safe_share_path(data.get("path", ""))
    new_name = str(data.get("name", "")).strip()

    if not new_name or new_name in (".", "..") or "/" in new_name or "\\" in new_name:
        return jsonify({"status": "error", "message": "Invalid name"}), 400

    if old_full is None or not os.path.exists(old_full) or os.path.abspath(old_full) == os.path.abspath(ROCK_SHARE_FOLDER):
        return jsonify({"status": "error", "message": "Item not found"}), 404

    new_full = safe_share_path(os.path.join(share_relative_path(os.path.dirname(old_full)), new_name))
    if new_full is None:
        return jsonify({"status": "error", "message": "Invalid name"}), 400
    if os.path.exists(new_full):
        return jsonify({"status": "error", "message": "That name already exists"}), 409

    try:
        os.rename(old_full, new_full)
        return jsonify({"status": "success", "message": "Renamed"})
    except Exception as error:
        print("Rename:", error)
        return jsonify({"status": "error", "message": "Rename failed"}), 500


@app.route("/files/delete", methods=["POST"])
def files_delete():
    security = api_security()
    if security:
        return security

    full = safe_share_path((request.get_json() or {}).get("path", ""))

    if full is None or not os.path.exists(full) or os.path.abspath(full) == os.path.abspath(ROCK_SHARE_FOLDER):
        return jsonify({"status": "error", "message": "Item not found"}), 404

    try:
        if os.path.isdir(full):
            os.rmdir(full)
        else:
            os.remove(full)
        return jsonify({"status": "success", "message": "Deleted"})
    except OSError:
        return jsonify({"status": "error", "message": "Folder must be empty before deleting it"}), 409
    except Exception as error:
        print("Delete:", error)
        return jsonify({"status": "error", "message": "Delete failed"}), 500


# =========================================================
# ROCK CLIPBOARD
# =========================================================

@app.route(
    "/clipboard/set",
    methods=["POST"]
)
def clipboard_set():

    security = api_security()

    if security:
        return security

    data = request.get_json() or {}
    value = data.get("text", "")

    if not isinstance(value, str):
        return jsonify({
            "status": "error",
            "message": "Invalid clipboard text"
        }), 400

    # Keep the endpoint text-only and place a reasonable size limit.
    if len(value) > 200000:
        return jsonify({
            "status": "error",
            "message": "Clipboard text is too large"
        }), 413

    try:
        pyperclip.copy(value)

        return jsonify({
            "status": "success",
            "message": "Copied to laptop clipboard"
        })

    except Exception as error:
        print("Clipboard set:", error)

        return jsonify({
            "status": "error",
            "message": "Could not access laptop clipboard"
        }), 500


@app.route(
    "/clipboard/get",
    methods=["POST"]
)
def clipboard_get():

    security = api_security()

    if security:
        return security

    try:
        value = pyperclip.paste()

        return jsonify({
            "status": "success",
            "text": value,
            "message": "Laptop clipboard received"
        })

    except Exception as error:
        print("Clipboard get:", error)

        return jsonify({
            "status": "error",
            "message": "Could not access laptop clipboard"
        }), 500


# =========================================================
# YOUTUBE SEARCH
# =========================================================

@app.route(
    "/youtube/search",
    methods=["POST"]
)
def youtube_search():

    security = api_security()

    if security:

        return security


    data = request.get_json() or {}

    query = data.get(
        "query",
        ""
    ).strip()


    if not query:

        return jsonify({
            "status": "error",
            "message": "Enter a search"
        }), 400


    try:

        options = {

            "quiet": True,

            "no_warnings": True,

            "extract_flat": True,

            "skip_download": True

        }


        with yt_dlp.YoutubeDL(
            options
        ) as ydl:

            info = ydl.extract_info(

                "ytsearch10:"
                + query,

                download=False

            )


        results = []


        for item in (
            info.get(
                "entries",
                []
            )
            or []
        ):

            if not item:

                continue


            video_id = item.get(
                "id"
            )


            if not video_id:

                continue


            results.append({

                "id":
                    video_id,

                "title":
                    item.get(
                        "title"
                    )
                    or
                    "Untitled",

                "channel":
                    item.get(
                        "channel"
                    )
                    or
                    item.get(
                        "uploader"
                    )
                    or
                    ""

            })


        return jsonify({

            "status":
                "success",

            "results":
                results

        })


    except Exception as error:

        print(
            "YouTube search:",
            error
        )


        return jsonify({

            "status":
                "error",

            "message":
                "YouTube search failed"

        }), 500


# =========================================================
# PLAY YOUTUBE VIDEO
# =========================================================

@app.route(
    "/youtube/play",
    methods=["POST"]
)
def youtube_play():

    security = api_security()

    if security:

        return security


    data = request.get_json() or {}

    video_id = data.get(
        "id",
        ""
    ).strip()


    # YouTube IDs use a limited character set.
    if not video_id:

        return jsonify({
            "status": "error",
            "message": "Invalid video"
        }), 400


    if not all(

        character.isalnum()
        or
        character in "-_"

        for character
        in video_id

    ):

        return jsonify({
            "status": "error",
            "message": "Invalid video ID"
        }), 400


    url = (
        "https://www.youtube.com/watch?v="
        + video_id
    )


    if not navigate_brave_url(
        url
    ):

        return jsonify({
            "status": "error",
            "message": "Brave not found"
        }), 500


    return jsonify({
        "status": "success",
        "message": "Opening video"
    })


# =========================================================
# YOUTUBE REMOTE
# =========================================================

@app.route(
    "/youtube/control",
    methods=["POST"]
)
def youtube_control():

    security = api_security()

    if security:

        return security


    data = request.get_json() or {}

    action = data.get(
        "action"
    )


    if not focus_brave():

        return jsonify({
            "status": "error",
            "message": "Brave not found"
        }), 404


    # YouTube-specific shortcuts.
    #
    # k = play/pause
    # j = backward 10 sec
    # l = forward 10 sec
    # m = mute
    # f = fullscreen
    # c = captions
    # t = theater
    # shift+n = next video
    # shift+p = previous video


    if action == "bring_front":

        # focus_brave() already restored and activated Brave.
        pass


    elif action == "play":

        pyautogui.press(
            "k"
        )


    elif action == "back10":

        pyautogui.press(
            "j"
        )


    elif action == "forward10":

        pyautogui.press(
            "l"
        )


    elif action == "mute":

        pyautogui.press(
            "m"
        )


    elif action == "fullscreen":

        pyautogui.press(
            "f"
        )


    elif action == "captions":

        pyautogui.press(
            "c"
        )


    elif action == "theater":

        pyautogui.press(
            "t"
        )


    elif action == "volume_up":

        pyautogui.press(
            "up"
        )


    elif action == "volume_down":

        pyautogui.press(
            "down"
        )


    elif action == "next":

        pyautogui.hotkey(
            "shift",
            "n"
        )


    elif action == "previous":

        pyautogui.hotkey(
            "shift",
            "p"
        )


    if action == "bring_front":

        # focus_brave() already restored and activated Brave.
        pass


    elif action == "close_tab":

        pyautogui.hotkey(
            "ctrl",
            "w"
        )


    else:

        return jsonify({
            "status": "error",
            "message": "Invalid YouTube action"
        }), 400


    return jsonify({
        "status": "success",
        "message": "Command sent"
    })


# =========================================================
# FIND CORRECT LAN IP
# =========================================================

def get_lan_ip():

    sock = socket.socket(
        socket.AF_INET,
        socket.SOCK_DGRAM
    )

    try:
        # No actual data needs to be sent.
        # This lets Windows choose the active network adapter.
        sock.connect(("8.8.8.8", 80))

        ip = sock.getsockname()[0]

        return ip

    except Exception:
        return "127.0.0.1"

    finally:
        sock.close()


# =========================================================
# START GVA-LR
# =========================================================

if __name__ == "__main__":

    lan_ip = get_lan_ip()

    print()
    print("========================================")
    print("              ⚡ GVA-LR")
    print("========================================")
    print()
    print("💻 Laptop:")
    print("   http://127.0.0.1:5000")
    print()
    print("📱 PHONE - OPEN THIS:")
    print()
    print(f"   http://{lan_ip}:5000")
    if lan_ip != "127.0.0.1":
        import qrcode
        qr = qrcode.QRCode(border=3)
        qr.add_data(f"http://{lan_ip}:5000/")
        qr.make(fit=True)
        qr.print_ascii(invert=True)
    print()
    print("🔐 GVA-LR authentication enabled")
    print()
    print("🎬 Videos :", VIDEO_FOLDER)
    print("📝 Notes  :", NOTES_FOLDER)
    print()
    print("⚠ Use HTTP, not HTTPS")
    print("⚠ Keep GVA-LR on your trusted local network")
    print()
    print("========================================")
    print()

    app.run(
        host="0.0.0.0",
        port=5000,
        debug=False
    )
