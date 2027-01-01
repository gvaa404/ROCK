"""Linux desktop controls. Require brightnessctl and a PulseAudio-compatible pactl."""
import os
import re
import subprocess


def _read(*command):
    return subprocess.run(command, text=True, timeout=5, capture_output=True, check=True,
                          env={**os.environ, "LC_ALL": "C"}).stdout.strip()


def get_brightness():
    return round(100 * int(_read("brightnessctl", "get")) / int(_read("brightnessctl", "max")))


def set_brightness_value(value):
    _read("brightnessctl", "set", f"{min(100, max(1, value))}%")
    return get_brightness()


def get_system_volume():
    output = _read("pactl", "get-sink-volume", "@DEFAULT_SINK@")
    match = re.search(r"(\d+)%", output)
    if not match:
        raise ValueError("Unknown output from pactl")
    muted = _read("pactl", "get-sink-mute", "@DEFAULT_SINK@").endswith("yes")
    return int(match[1]), muted


def set_system_volume_value(value):
    _read("pactl", "set-sink-volume", "@DEFAULT_SINK@", f"{min(100, max(0, value))}%")
    return get_system_volume()[0]


def toggle_system_mute():
    _read("pactl", "set-sink-mute", "@DEFAULT_SINK@", "toggle")
    return get_system_volume()[1]
