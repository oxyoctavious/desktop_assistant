"""Windows runtime preflight for the O.R.I.O.N. HUD."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path
import shutil
import socket
import subprocess
import sys

from luna.voice import pick_microphone_device


ROOT = Path(__file__).resolve().parent.parent
RENDERER_DIR = ROOT / "renderer"
VITE_ENTRY = RENDERER_DIR / "node_modules" / "vite" / "bin" / "vite.js"
BRIDGE_HOST = "127.0.0.1"
BRIDGE_PORT = 8765
WEBVIEW2_CLIENT_ID = "{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"


@dataclass(frozen=True)
class RuntimeCheck:
    name: str
    ok: bool
    detail: str
    required: bool = True


def port_in_use(host: str, port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.35)
        return sock.connect_ex((host, port)) == 0


def free_loopback_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind((BRIDGE_HOST, 0))
        return int(sock.getsockname()[1])


def check_node() -> RuntimeCheck:
    node = shutil.which("node")
    if not node:
        return RuntimeCheck(
            "node",
            False,
            "Node.js was not found. Install Node.js, reopen PowerShell, and try again.",
        )
    return RuntimeCheck("node", True, node)


def check_vite() -> RuntimeCheck:
    if VITE_ENTRY.is_file():
        return RuntimeCheck("vite", True, str(VITE_ENTRY))
    return RuntimeCheck(
        "vite",
        False,
        "Renderer dependencies are missing. Run 'npm.cmd install' in the renderer folder.",
    )


def check_bridge_port(host: str = BRIDGE_HOST, port: int = BRIDGE_PORT) -> RuntimeCheck:
    if port_in_use(host, port):
        return RuntimeCheck(
            "bridge-port",
            False,
            f"Port {port} is already in use, so ORION cannot start its 3D bridge. "
            "Stop the other ORION process (Gui.py or a leftover renderer_app.py) and retry.",
        )
    return RuntimeCheck("bridge-port", True, f"{host}:{port} is free")


def check_pywebview() -> RuntimeCheck:
    try:
        import webview  # noqa: F401
    except ImportError as exc:
        return RuntimeCheck(
            "pywebview",
            False,
            f"pywebview is not installed; opening the HUD in the browser. ({exc})",
            required=False,
        )
    return RuntimeCheck("pywebview", True, "pywebview import ok", required=False)


def check_webview2() -> RuntimeCheck:
    if sys.platform != "win32":
        return RuntimeCheck("webview2", False, "WebView2 is Windows-only", required=False)
    try:
        import winreg
    except ImportError as exc:
        return RuntimeCheck("webview2", False, str(exc), required=False)
    roots = (
        (
            winreg.HKEY_LOCAL_MACHINE,
            rf"SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{WEBVIEW2_CLIENT_ID}",
        ),
        (
            winreg.HKEY_LOCAL_MACHINE,
            rf"SOFTWARE\Microsoft\EdgeUpdate\Clients\{WEBVIEW2_CLIENT_ID}",
        ),
        (
            winreg.HKEY_CURRENT_USER,
            rf"SOFTWARE\Microsoft\EdgeUpdate\Clients\{WEBVIEW2_CLIENT_ID}",
        ),
    )
    for hive, path in roots:
        try:
            with winreg.OpenKey(hive, path) as key:
                version, _typ = winreg.QueryValueEx(key, "pv")
            if str(version).strip() and str(version) != "0.0.0.0":
                return RuntimeCheck("webview2", True, f"runtime {version}", required=False)
        except OSError:
            continue
    return RuntimeCheck(
        "webview2",
        False,
        "Install the Edge WebView2 runtime, or use --browser / LUNA_HUD_BROWSER=1.",
        required=False,
    )


def check_speech_recognition() -> RuntimeCheck:
    try:
        import speech_recognition  # noqa: F401
    except ImportError as exc:
        return RuntimeCheck(
            "speech-recognition",
            False,
            f"SpeechRecognition not installed: {exc}",
            required=False,
        )
    return RuntimeCheck("speech-recognition", True, "import ok", required=False)


def check_pyaudio() -> RuntimeCheck:
    try:
        import pyaudio  # noqa: F401
    except ImportError as exc:
        return RuntimeCheck(
            "pyaudio",
            False,
            "Microphone backend PyAudio is not installed. "
            f"Run '{sys.executable} -m pip install PyAudio'. ({exc})",
            required=False,
        )
    return RuntimeCheck("pyaudio", True, "import ok", required=False)


def check_microphone() -> RuntimeCheck:
    index, name = pick_microphone_device()
    if name is None:
        return RuntimeCheck(
            "microphone",
            False,
            "No microphone was found. Plug one in, then allow LUNA to use it in Windows privacy settings.",
            required=False,
        )
    detail = name if index is None else f"{index}: {name}"
    return RuntimeCheck("microphone", True, detail, required=False)


def check_sapi() -> RuntimeCheck:
    if sys.platform != "win32":
        return RuntimeCheck("sapi", False, "SAPI is Windows-only", required=False)
    script = (
        "import pythoncom, win32com.client\n"
        "pythoncom.CoInitialize()\n"
        "speaker = win32com.client.Dispatch('SAPI.SpVoice')\n"
        "print(int(speaker.GetVoices().Count))\n"
    )
    try:
        completed = subprocess.run(
            [sys.executable, "-c", script],
            capture_output=True,
            text=True,
            timeout=8,
        )
    except Exception as extra:
        return RuntimeCheck("sapi", False, f"Windows SAPI unavailable: {extra}", required=False)
    if completed.returncode != 0:
        detail = (completed.stderr or completed.stdout or "SAPI probe failed").strip()
        return RuntimeCheck("sapi", False, f"Windows SAPI unavailable: {detail}", required=False)
    try:
        count = int((completed.stdout or "0").strip().splitlines()[-1])
    except ValueError:
        return RuntimeCheck("sapi", False, "Windows SAPI probe returned no voice count.", required=False)
    if count < 1:
        return RuntimeCheck("sapi", False, "Windows SAPI has no installed voices.", required=False)
    return RuntimeCheck("sapi", True, f"{count} voice(s)", required=False)


def check_edge_tts() -> RuntimeCheck:
    try:
        import edge_tts  # noqa: F401
    except ImportError as extra:
        return RuntimeCheck("edge-tts", False, f"edge-tts not installed: {extra}", required=False)
    return RuntimeCheck("edge-tts", True, "import ok", required=False)


def check_pyttsx3() -> RuntimeCheck:
    try:
        import pyttsx3  # noqa: F401
    except ImportError as extra:
        return RuntimeCheck("pyttsx3", False, f"pyttsx3 not installed: {extra}", required=False)
    return RuntimeCheck("pyttsx3", True, "import ok", required=False)


def collect_runtime_checks() -> list[RuntimeCheck]:
    return [
        check_node(),
        check_vite(),
        check_bridge_port(),
        check_pywebview(),
        check_webview2(),
        check_speech_recognition(),
        check_pyaudio(),
        check_microphone(),
        check_sapi(),
        check_edge_tts(),
        check_pyttsx3(),
    ]


def missing_dependency_message(check: RuntimeCheck) -> str:
    return check.detail


def runtime_report() -> dict:
    checks = collect_runtime_checks()
    return {
        "platform": sys.platform,
        "python": sys.executable,
        "checks": [asdict(item) for item in checks],
    }
