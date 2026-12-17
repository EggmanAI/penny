# penny_settings.py - which model thinks for Penny, her settings, and the window where you choose.
import base64
import ctypes
import json
import os
import re
import shutil
import sys
import threading
from ctypes import wintypes
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]  # the project folder
NAME = "penny" if (HERE / "penny_plans.py").exists() else "penny-app"  # both versions can live on one PC
HOME = Path.home() / f".{NAME}"
FILE = HOME / "settings.json"
# The versions for other people leave these out: their makers do not allow plans in somebody else's app.
PLANS = {"claudecode", "chatgpt"} if (HERE / "penny_plans.py").exists() else set()
# (name, what you need, engine spec, variable its key goes in, where to get the key)
MODELS = tuple(m for m in (
    ("OpenRouter", "Sign in with one click. Claude, GPT and Gemini with one account.", "openrouter:anthropic/claude-sonnet-5.5", "OPENROUTER_API_KEY",
     "https://openrouter.ai/keys"),
    ("Google Gemini", "Needs a key. Google has a free one.", "gemini:gemini-3.8-flash", "GEMINI_API_KEY", "https://aistudio.google.com/apikey"),
    ("OpenAI", "Needs a key. You pay for what you use.", "openai:gpt-6.1-terra", "OPENAI_API_KEY", "https://platform.openai.com/api-keys"),
    ("Anthropic", "Needs a key. You pay for what you use.", "anthropic:claude-sonnet-5-5", "ANTHROPIC_API_KEY", "https://console.anthropic.com"),
    ("On this PC, with Ollama", "Free and private. Needs a model that can see pictures.", "ollama:qwen3.5:9b", None, "https://ollama.com"),
) if m[2].split(":")[0] in PLANS or m[2].split(":")[0] not in ("claudecode", "chatgpt"))


# ----------------------------------------------------------------- the file
def load():
    try:
        return json.loads(FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save(**settings):
    HOME.mkdir(parents=True, exist_ok=True)
    spare = FILE.with_suffix(".new")
    spare.write_text(json.dumps({**load(), **settings}, indent=1), encoding="utf-8")
    os.replace(spare, FILE)


def provider():
    return load().get("provider") or MODELS[0][2]


class _Blob(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("data", ctypes.POINTER(ctypes.c_char))]


def _windows(work, data):
    """Windows locks and unlocks it for this user on this PC only."""
    crypt, kernel = ctypes.WinDLL("crypt32"), ctypes.WinDLL("kernel32")
    given, out = _Blob(len(data), ctypes.cast(ctypes.create_string_buffer(data, len(data)), ctypes.POINTER(ctypes.c_char))), _Blob()
    if not getattr(crypt, work)(ctypes.byref(given), None, None, None, None, 1, ctypes.byref(out)):
        raise OSError("Windows could not lock or unlock the key")
    try:
        return ctypes.string_at(out.data, out.size)
    finally:
        kernel.LocalFree.argtypes = [ctypes.c_void_p]
        kernel.LocalFree(ctypes.cast(out.data, ctypes.c_void_p))


def keep_key(name, key):
    save(keys={**load().get("keys", {}), name: base64.b64encode(_windows("CryptProtectData", key.encode())).decode()})


def engine_env():
    """The keys and custom endpoint URL, for the engine only."""
    cfg = load()
    out = {}
    for name, locked in cfg.get("keys", {}).items():
        try:
            out[name] = _windows("CryptUnprotectData", base64.b64decode(locked)).decode()
        except (OSError, ValueError):
            pass  # made on another PC: it asks again
    custom_url = (cfg.get("custom_base_url") or "").strip()
    if custom_url:
        out["FREEFALL_OPENAI_COMPATIBLE_BASE_URL"] = custom_url
    return out


def effort_for(drawing=False):
    """Saved effort level ('low', 'medium', 'high') for talking/teaching vs drawings."""
    cfg = load()
    # With a key every picture is paid for: the careful second look only when somebody asks for it.
    usual = "low" if not drawing else "high" if provider().startswith("claudecode") else "medium"
    val = cfg.get("draw_effort" if drawing else "talk_effort", usual)
    return val if val in ("low", "medium", "high") else usual


def found(spec):
    """Is what it needs on this PC?"""
    if spec.startswith("claudecode"):
        return bool(shutil.which("claude")) or (Path.home() / ".local/bin/claude.exe").exists()
    if spec.startswith("chatgpt"):
        return bool(shutil.which("codex"))
    if spec.startswith("ollama"):
        return bool(shutil.which("ollama"))
    return None


def provider_label(spec=None):
    """Friendly plain-words name for the active provider spec."""
    spec = spec or provider()
    vendor, _, model = spec.partition(":")
    names = {
        "claudecode": "Claude",
        "chatgpt": "ChatGPT",
        "codex": "ChatGPT",
        "gemini": "Google Gemini",
        "openai": "OpenAI",
        "anthropic": "Anthropic",
        "openrouter": "OpenRouter",
        "ollama": "Ollama (on this PC)",
        "openai-compatible": "Custom model",
    }
    base = names.get(vendor.lower(), vendor or "Model")
    return f"{base} ({model})" if model else base


def startup_shortcut():
    appdata = os.environ.get("APPDATA") or str(Path.home() / "AppData/Roaming")
    return Path(appdata) / "Microsoft/Windows/Start Menu/Programs/Startup/Penny.lnk"


def autostart_enabled():
    return startup_shortcut().exists()


def set_autostart(on):
    """Create or remove Penny's Windows Startup shortcut (--background). No admin needed."""
    link = startup_shortcut()
    if not on:
        try:
            link.unlink(missing_ok=True)
        except OSError:
            return False
        return True
    import subprocess

    link.parent.mkdir(parents=True, exist_ok=True)
    target = str(HERE / ".venv/Scripts/pythonw.exe")
    args = f'"{HERE / "app" / "penny_app.pyw"}" --background'
    icon = f"{HERE / 'app' / 'penny.ico'},0"
    ps = (
        "$s = (New-Object -ComObject WScript.Shell).CreateShortcut($env:PENNY_LNK); "
        "$s.TargetPath = $env:PENNY_TGT; $s.Arguments = $env:PENNY_ARG; "
        "$s.WorkingDirectory = $env:PENNY_DIR; $s.IconLocation = $env:PENNY_ICO; $s.Save()"
    )
    env = {
        **os.environ,
        "PENNY_LNK": str(link),
        "PENNY_TGT": target,
        "PENNY_ARG": args,
        "PENNY_DIR": str(HERE),
        "PENNY_ICO": icon,
    }
    r = subprocess.run(["powershell", "-NoProfile", "-Command", ps], env=env, capture_output=True, creationflags=0x08000000, timeout=15)
    return r.returncode == 0 and link.exists()


def list_audio_devices():
    """Return (microphones, speakers) as deduplicated lists of display names."""
    mics, speakers = [], []
    try:
        import sounddevice

        for d in sounddevice.query_devices():
            name = str(d.get("name") or "").strip()
            if not name or name.startswith("Microsoft Sound Mapper") or name.startswith("Primary Sound"):
                continue
            if d.get("max_input_channels", 0) > 0 and name not in mics:
                mics.append(name)
            if d.get("max_output_channels", 0) > 0 and name not in speakers:
                speakers.append(name)
    except Exception:
        pass
    return mics, speakers


TRY = """
import asyncio, sys
from freefall.config import load_config
from freefall.providers import Message, get_provider
async def go():
    p = get_provider(sys.argv[1], load_config())
    text = ""
    async for piece in p.stream([Message("system", "Answer with one word."), Message("user", "Say: ready")], images=[], max_tokens=200):
        text += piece
    if hasattr(p, "aclose"):
        await p.aclose()
    print("ANSWER", text.strip()[:80])
asyncio.run(asyncio.wait_for(go(), 40))
"""


def try_model(spec, env):
    """"" when it answers, else what went wrong."""
    import subprocess

    done = subprocess.run([str(HERE / ".venv/Scripts/python.exe"), "-c", TRY, spec], cwd=HERE, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", env={**os.environ, **env, "PYTHONUTF8": "1"}, creationflags=0x08000000, timeout=60)
    if re.search(r"ANSWER \S", done.stdout):
        return ""
    lines = [line for line in (done.stderr or done.stdout).strip().splitlines() if line.strip()]
    return (lines[-1] if lines else "It gave no answer.").split(": ", 1)[-1][:220]


def Setup(then=lambda: None, first=False, penny=None):
    """Unified Penny Home & Settings window (replaces the old model-only dialog)."""
    from penny_home import HomeWindow

    return HomeWindow(penny=penny, first_start=first, on_model_saved=then)


def first_setup(app):
    """The first start: opens the guided setup inside the Penny window."""
    if "claudecode" in PLANS and found(MODELS[0][2]) and "--setup" not in sys.argv:
        save(provider=MODELS[0][2])
        return True
    from penny_home import HomeWindow

    win = HomeWindow(first_start=True)
    return bool(win.exec_setup())
