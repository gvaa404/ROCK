import subprocess

try:
    import comtypes
    from pycaw.pycaw import AudioUtilities
    AUDIO_CONTROL_AVAILABLE = True
except ImportError:
    AUDIO_CONTROL_AVAILABLE = False

def _run_brightness_powershell(command):

    result = subprocess.run(
        [
            "powershell.exe",
            "-NoProfile",
            "-Command",
            command
        ],
        capture_output=True,
        text=True,
        timeout=5
    )

    if result.returncode != 0:
        raise RuntimeError(
            result.stderr.strip()
            or "Brightness command failed"
        )

    return result.stdout


def get_brightness():

    # Use the same WMI interface verified directly on this laptop.
    output = _run_brightness_powershell(
        "$m = Get-WmiObject -Namespace root/WMI "
        "-Class WmiMonitorBrightness; "
        "$m.CurrentBrightness"
    )

    values = [
        line.strip()
        for line in output.splitlines()
        if line.strip().isdigit()
    ]

    if not values:
        raise RuntimeError(
            "Brightness is not available"
        )

    return int(values[0])


def set_brightness_value(value):

    value = max(
        0,
        min(
            100,
            int(value)
        )
    )

    # This exact Get-WmiObject + WmiSetBrightness form was
    # verified successfully on the laptop before integration.
    command = (
        "$m = Get-WmiObject -Namespace root/WMI "
        "-Class WmiMonitorBrightnessMethods; "
        f"$m.WmiSetBrightness(1,{value}) | Out-Null"
    )

    _run_brightness_powershell(command)

    return value


def _with_volume_endpoint(callback):

    if not AUDIO_CONTROL_AVAILABLE:
        raise RuntimeError(
            "Install audio support: "
            "pip install pycaw comtypes"
        )

    # Flask handles requests on worker threads. COM must be
    # initialized inside the thread that uses the audio endpoint.
    comtypes.CoInitialize()

    try:
        device = AudioUtilities.GetSpeakers()
        endpoint = device.EndpointVolume

        if endpoint is None:
            raise RuntimeError(
                "Windows audio endpoint is not available"
            )

        return callback(endpoint)

    finally:
        comtypes.CoUninitialize()


def get_system_volume():

    def read(endpoint):
        volume = round(
            endpoint.GetMasterVolumeLevelScalar()
            * 100
        )

        muted = bool(
            endpoint.GetMute()
        )

        return volume, muted

    return _with_volume_endpoint(read)


def set_system_volume_value(value):

    value = max(
        0,
        min(
            100,
            int(value)
        )
    )

    def write(endpoint):
        endpoint.SetMasterVolumeLevelScalar(
            value / 100.0,
            None
        )
        return value

    return _with_volume_endpoint(write)


def toggle_system_mute():

    def toggle(endpoint):
        muted = bool(
            endpoint.GetMute()
        )

        new_muted = not muted

        endpoint.SetMute(
            new_muted,
            None
        )

        return new_muted

    return _with_volume_endpoint(toggle)
