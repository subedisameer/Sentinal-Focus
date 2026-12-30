"""Windows integration: system proxy, certificate trust, Firefox, start-up, single instance.

Everything here is a no-op (returns a harmless value) on other platforms so the rest of the
program - and the test-suite - stay portable.
"""
from __future__ import annotations

import ctypes
import hashlib
import json
import os
import re
import subprocess
import sys
import time
from typing import Any

from . import __version__
from .config import atomic_write, data_dir
from .edition import APP_NAME, EDITION, RUN_NAME

IS_WINDOWS = os.name == "nt"
INET_KEY = r"Software\Microsoft\Windows\CurrentVersion\Internet Settings"
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
FF_MARK = "// sentinel-managed"
FF_LINE = 'user_pref("security.enterprise_roots.enabled", true); ' + FF_MARK
BYPASS = "localhost;127.*;[::1];<local>"
_NOWIN = 0x08000000  # CREATE_NO_WINDOW


def _orig_path() -> str:
    return os.path.join(data_dir(), "original_proxy.json")


def _run(cmd: list[str], timeout: int = 60) -> subprocess.CompletedProcess:
    return subprocess.run(
        cmd, capture_output=True, text=True, timeout=timeout, errors="replace",
        creationflags=_NOWIN if IS_WINDOWS else 0,
    )


# ------------------------------------------------------------------ proxy
def _notify_wininet() -> None:
    if not IS_WINDOWS:
        return
    wininet = ctypes.windll.wininet
    wininet.InternetSetOptionW(0, 39, 0, 0)  # SETTINGS_CHANGED
    wininet.InternetSetOptionW(0, 37, 0, 0)  # REFRESH


def read_proxy() -> dict[str, Any]:
    if not IS_WINDOWS:
        return {}
    import winreg
    out: dict[str, Any] = {}
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, INET_KEY) as k:
        for name in ("ProxyEnable", "ProxyServer", "ProxyOverride", "AutoConfigURL"):
            try:
                out[name] = winreg.QueryValueEx(k, name)[0]
            except FileNotFoundError:
                out[name] = None
    return out


def proxy_is_ours(port: int | None = None) -> bool:
    cur = read_proxy()
    if not cur or not cur.get("ProxyEnable") or not cur.get("ProxyServer"):
        return False
    server = str(cur["ProxyServer"])
    return server == f"127.0.0.1:{port}" if port else server.startswith("127.0.0.1:")


def set_proxy(port: int) -> None:
    """Point Windows (Chrome, Edge, Firefox-on-system-settings...) at our loopback proxy. Remembers the old setting once."""
    if not IS_WINDOWS:
        return
    import winreg
    cur = read_proxy()
    if not os.path.exists(_orig_path()) and not proxy_is_ours():
        atomic_write(_orig_path(), json.dumps(cur))
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, INET_KEY, 0, winreg.KEY_SET_VALUE) as k:
        winreg.SetValueEx(k, "ProxyServer", 0, winreg.REG_SZ, f"127.0.0.1:{port}")
        winreg.SetValueEx(k, "ProxyOverride", 0, winreg.REG_SZ, BYPASS)
        winreg.SetValueEx(k, "ProxyEnable", 0, winreg.REG_DWORD, 1)
        try:  # a PAC script would take precedence over a manual proxy
            winreg.DeleteValue(k, "AutoConfigURL")
        except FileNotFoundError:
            pass
    _notify_wininet()


def restore_proxy(force_off: bool = False) -> None:
    """Undo set_proxy. Only touches the registry if the proxy is still ours (never clobbers something the user changed)."""
    if not IS_WINDOWS:
        return
    import winreg
    ours = proxy_is_ours()
    saved: dict[str, Any] | None = None
    try:
        with open(_orig_path(), "r", encoding="utf-8") as f:
            saved = json.load(f)
    except (OSError, ValueError):
        pass
    if ours or force_off:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, INET_KEY, 0, winreg.KEY_SET_VALUE) as k:
            spec = {"ProxyServer": winreg.REG_SZ, "ProxyOverride": winreg.REG_SZ, "AutoConfigURL": winreg.REG_SZ, "ProxyEnable": winreg.REG_DWORD}
            for name, typ in spec.items():
                val = (saved or {}).get(name)
                if val in (None, "") or (not saved and name != "ProxyEnable"):
                    if name == "ProxyEnable":
                        winreg.SetValueEx(k, name, 0, typ, 0)
                    else:
                        try:
                            winreg.DeleteValue(k, name)
                        except FileNotFoundError:
                            pass
                else:
                    winreg.SetValueEx(k, name, 0, typ, val)
        _notify_wininet()
    try:
        os.unlink(_orig_path())
    except OSError:
        pass


def original_proxy_summary() -> str | None:
    try:
        with open(_orig_path(), "r", encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        return None
    if d.get("AutoConfigURL"):
        return f"PAC script {d['AutoConfigURL']}"
    if d.get("ProxyEnable") and d.get("ProxyServer"):
        return str(d["ProxyServer"])
    return None


# ------------------------------------------------------------------ certificate
def cert_thumbprint(path: str) -> str | None:
    try:
        with open(path, "rb") as f:
            raw = f.read()
    except OSError:
        return None
    if b"BEGIN CERTIFICATE" in raw:
        import base64
        raw = base64.b64decode(b"".join(raw.split(b"-----")[2].split()))
    return hashlib.sha1(raw, usedforsecurity=False).hexdigest().lower()


def cert_installed(cer_path: str) -> bool:
    if not IS_WINDOWS:
        return False
    tp = cert_thumbprint(cer_path)
    if not tp:
        return False
    r = _run(["certutil", "-user", "-store", "Root"])
    return tp in re.sub(r"\s+", "", r.stdout.lower())


def install_cert(cer_path: str) -> tuple[bool, str]:
    """Adds the CA to the current user's trusted roots (no administrator rights; Windows asks you to confirm)."""
    if not IS_WINDOWS:
        return False, "Certificate installation is only automated on Windows."
    r = _run(["certutil", "-user", "-addstore", "Root", cer_path], timeout=180)
    ok = r.returncode == 0 and cert_installed(cer_path)
    return ok, "" if ok else (r.stdout + r.stderr).strip()[-300:] or "Windows did not install the certificate."


def remove_cert(cer_path: str) -> tuple[bool, str]:
    if not IS_WINDOWS:
        return False, "Not on Windows."
    tp = cert_thumbprint(cer_path)
    if not tp:
        return True, ""
    r = _run(["certutil", "-user", "-delstore", "Root", tp], timeout=120)
    return not cert_installed(cer_path), (r.stdout + r.stderr).strip()[-300:]


# ------------------------------------------------------------------ Firefox (uses its own certificate store)
def _firefox_profiles() -> list[str]:
    base = os.path.join(os.environ.get("APPDATA", ""), "Mozilla", "Firefox", "Profiles")
    try:
        return [os.path.join(base, d) for d in os.listdir(base) if os.path.isdir(os.path.join(base, d))]
    except OSError:
        return []


def firefox_status() -> dict[str, Any]:
    profiles = _firefox_profiles()
    enabled = 0
    for p in profiles:
        try:
            with open(os.path.join(p, "user.js"), "r", encoding="utf-8") as f:
                enabled += FF_MARK in f.read()
        except OSError:
            pass
    return {"profiles": len(profiles), "enabled": enabled}


def firefox_enable(on: bool) -> int:
    n = 0
    for p in _firefox_profiles():
        path = os.path.join(p, "user.js")
        try:
            try:
                with open(path, "r", encoding="utf-8") as f:
                    lines = [ln for ln in f.read().splitlines() if FF_MARK not in ln]
            except FileNotFoundError:
                lines = []
            if on:
                lines.append(FF_LINE)
            atomic_write(path, "\n".join(lines) + ("\n" if lines else ""), private=False)
            n += 1
        except OSError:
            continue
    return n


# ------------------------------------------------------------------ start-up
def _launch_parts() -> tuple[str, str | None, str]:
    """(program, launcher script or None when running as the packaged app, folder)."""
    if getattr(sys, "frozen", False):
        return sys.executable, None, os.path.dirname(sys.executable)
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    exe = sys.executable
    if exe.lower().endswith("python.exe"):
        w = exe[:-10] + "pythonw.exe"
        exe = w if os.path.exists(w) else exe
    return exe, os.path.join(root, "Sentinel.pyw"), root


def _launch_command() -> str:
    exe, script, _ = _launch_parts()
    return f'"{exe}" "{script}"' if script else f'"{exe}"'


def autostart_enabled() -> bool:
    if not IS_WINDOWS:
        return False
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            return bool(winreg.QueryValueEx(k, RUN_NAME)[0])
    except FileNotFoundError:
        return False


def set_autostart(on: bool) -> None:
    if not IS_WINDOWS:
        return
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
        if on:
            winreg.SetValueEx(k, RUN_NAME, 0, winreg.REG_SZ, _launch_command())
        else:
            try:
                winreg.DeleteValue(k, RUN_NAME)
            except FileNotFoundError:
                pass


# ------------------------------------------------------------------ Start menu / desktop shortcuts
_PS_SHORTCUT = (
    "$ErrorActionPreference='Stop';"
    "$w=New-Object -ComObject WScript.Shell;"
    "$paths=@($env:SENT_START);"
    "if($env:SENT_DESKTOP -eq '1'){$paths+=Join-Path ([Environment]::GetFolderPath('Desktop')) ($env:SENT_NAME + '.lnk')};"
    "foreach($p in $paths){$s=$w.CreateShortcut($p);$s.TargetPath=$env:SENT_TARGET;$s.Arguments=$env:SENT_ARGS;"
    "$s.WorkingDirectory=$env:SENT_DIR;$s.IconLocation=$env:SENT_ICON;$s.Description=$env:SENT_NAME;$s.Save()}"
)


def _start_menu_lnk() -> str:
    return os.path.join(os.environ.get("APPDATA", ""), "Microsoft", "Windows", "Start Menu", "Programs", APP_NAME + ".lnk")


def ensure_icon() -> str:
    """Writes sentinel.ico (shield) into the data folder and returns its path.

    Always rewritten (it's a handful of PIL shapes - under a few milliseconds), never only
    written once: a shortcut's .ico used to go stale the moment the icon's design changed in a
    later update, since nothing ever touched the file again after its first run."""
    path = os.path.join(data_dir(), "sentinel.ico")
    from .tray import make_icon
    make_icon(size=256).save(path, format="ICO", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    return path


def shortcuts_exist() -> bool:
    return IS_WINDOWS and os.path.exists(_start_menu_lnk())


def create_shortcuts(desktop: bool = False) -> tuple[bool, str]:
    """Adds Sentinel to the Start menu (so it can be pinned to Start and the taskbar), optionally to the desktop."""
    if not IS_WINDOWS:
        return False, "Shortcuts are created on Windows only."
    exe, script, root = _launch_parts()
    env = dict(os.environ, SENT_START=_start_menu_lnk(), SENT_TARGET=exe, SENT_ARGS=f'"{script}"' if script else "", SENT_DIR=root, SENT_NAME=APP_NAME,
               SENT_ICON=ensure_icon() + ",0", SENT_DESKTOP="1" if desktop else "0")
    os.makedirs(os.path.dirname(env["SENT_START"]), exist_ok=True)
    r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", _PS_SHORTCUT],
                       capture_output=True, text=True, timeout=60, env=env, errors="replace", creationflags=_NOWIN)
    ok = r.returncode == 0 and os.path.exists(env["SENT_START"])
    return ok, "" if ok else (r.stderr or r.stdout).strip()[-300:] or "Windows could not create the shortcut."


def remove_shortcuts() -> None:
    if not IS_WINDOWS:
        return
    paths = [_start_menu_lnk(), os.path.join(os.path.expanduser("~"), "Desktop", APP_NAME + ".lnk")]
    for p in paths:
        try:
            os.unlink(p)
        except OSError:
            pass


def first_run_setup() -> None:
    """Once per install: start with Windows and appear in the Start menu. Afterwards just keep paths current."""
    if not IS_WINDOWS:
        return
    flag = os.path.join(data_dir(), "setup_done")
    try:
        if not os.path.exists(flag):
            set_autostart(True)
            create_shortcuts()
            atomic_write(flag, "1", private=False)
        else:  # the folder may have been moved: refresh the stored paths
            if autostart_enabled():
                set_autostart(True)
            if shortcuts_exist():
                create_shortcuts()
    except Exception:
        pass
    try:
        register_app()  # own try/except: must never block the steps above if this one fails
    except Exception:
        pass


# ------------------------------------------------------------------ Settings > Apps > Installed apps
UNINSTALL_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall" + "\\" + RUN_NAME
PUBLISHER = "RUDRA LLC."  # keep in step with installer/sentinel.iss's publisher name


def _dir_size(root: str) -> int:
    total = 0
    for dirpath, _dirs, files in os.walk(root):
        for name in files:
            try:
                total += os.path.getsize(os.path.join(dirpath, name))
            except OSError:
                pass
    return total


def _display_icon() -> str:
    if getattr(sys, "frozen", False):
        return f"{sys.executable},0"
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    ico = os.path.join(root, "assets", f"{EDITION}.ico")
    return ico if os.path.exists(ico) else ensure_icon()


def uninstall_entry(version: str) -> dict[str, Any]:
    """What Settings > Apps > Installed apps shows for Sentinel, and what it runs to remove it.
    A plain dict (no registry access) so it's easy to check in a test without touching Windows."""
    _exe, _script, root = _launch_parts()
    cmd = _launch_command()
    return {
        "DisplayName": APP_NAME,
        "DisplayVersion": version,
        "Publisher": PUBLISHER,
        "DisplayIcon": _display_icon(),
        "InstallLocation": root,
        "InstallDate": time.strftime("%Y%m%d"),
        "UninstallString": f"{cmd} --uninstall-app",
        "QuietUninstallString": f"{cmd} --uninstall-app --quiet",
        "EstimatedSize": max(1, _dir_size(root) // 1024),  # KB, as Windows expects
        "NoModify": 1,
        "NoRepair": 1,
    }


def register_app() -> None:
    """So Sentinel shows up in Settings > Apps > Installed apps, with a working Uninstall button.
    Safe to call on every launch (first_run_setup already does something similar for shortcuts):
    paths get refreshed if the install moved, but the original install date is kept, not bumped.

    A no-op for a compiled, installer-built copy: the Inno Setup installer already registers its
    own entry (under its own AppId, not RUN_NAME) with a real compiled uninstaller, so writing a
    second one here would just show Sentinel twice in Settings > Apps. This is specifically for the
    source + install.bat distribution, which has no installer of its own to do that for it."""
    if not IS_WINDOWS or getattr(sys, "frozen", False):
        return
    import winreg
    entry = uninstall_entry(__version__)
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY) as k:
            entry["InstallDate"] = winreg.QueryValueEx(k, "InstallDate")[0] or entry["InstallDate"]
    except (FileNotFoundError, OSError):
        pass
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY) as k:
        for name, value in entry.items():
            if isinstance(value, int):
                winreg.SetValueEx(k, name, 0, winreg.REG_DWORD, value)
            else:
                winreg.SetValueEx(k, name, 0, winreg.REG_SZ, str(value))


def app_registered() -> bool:
    if not IS_WINDOWS:
        return False
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY):
            return True
    except FileNotFoundError:
        return False


def unregister_app() -> None:
    if not IS_WINDOWS:
        return
    import winreg
    try:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY)
    except FileNotFoundError:
        pass


def ask_user(message: str) -> bool:
    """A Yes/No box -- used during uninstall, where there's no dashboard page left to ask from."""
    if not IS_WINDOWS:
        return False
    MB_YESNO, MB_ICONQUESTION, MB_TOPMOST, IDYES = 0x04, 0x20, 0x00040000, 6
    try:
        return ctypes.windll.user32.MessageBoxW(0, message, APP_NAME, MB_YESNO | MB_ICONQUESTION | MB_TOPMOST) == IDYES
    except Exception:
        return False


_PS_STOP_OTHERS = (
    "$ErrorActionPreference='SilentlyContinue';"
    "Get-CimInstance Win32_Process | Where-Object { "
    "$_.ProcessId -ne $env:SENT_PID -and $_.CommandLine -notlike '*--uninstall*' -and ("
    "(($_.Name -eq 'pythonw.exe' -or $_.Name -eq 'python.exe') -and $_.CommandLine -like '*Sentinel.pyw*') -or "
    "$_.Name -eq 'SentinelGuard.exe' -or $_.Name -eq 'SentinelFocus.exe'"
    ") } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }"
)


def stop_other_instances() -> None:
    """Kills every other running copy of Sentinel (either edition, source or compiled), so it can't
    re-apply the proxy mid-uninstall or hold its own files open. Never touches this process, or one
    that's itself already mid-repair/uninstall."""
    if not IS_WINDOWS:
        return
    env = dict(os.environ, SENT_PID=str(os.getpid()))
    try:
        subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", _PS_STOP_OTHERS],
                       capture_output=True, text=True, timeout=30, env=env, errors="replace", creationflags=_NOWIN)
    except Exception:
        pass


def delete_later(paths: list[str]) -> None:
    """Deletes the given folders/files a few seconds from now, once this process (and anything else
    holding them open) has had time to exit -- a running program can't delete the files it's running
    from. Used for 'delete my settings' / 'delete the program files' during uninstall."""
    if not IS_WINDOWS or not paths:
        return
    parts = [f'rmdir /s /q "{p}"' if os.path.isdir(p) else f'del /f /q "{p}"' for p in paths]
    cmd = "ping -n 4 127.0.0.1 >nul & " + " & ".join(parts)
    try:
        subprocess.Popen(["cmd", "/c", cmd], creationflags=_NOWIN, close_fds=True)
    except Exception:
        pass


# ------------------------------------------------------------------ single instance
def tell_user(message: str) -> None:
    """A message box, for the packaged (windowless) app where print() goes nowhere."""
    if IS_WINDOWS:
        try:
            ctypes.windll.user32.MessageBoxW(0, message, APP_NAME, 0x40)
            return
        except Exception:
            pass
    print(message)


_mutex = None


def acquire_single_instance() -> bool:
    global _mutex
    if not IS_WINDOWS:
        return True
    _mutex = ctypes.windll.kernel32.CreateMutexW(None, False, "Local\\SentinelSingleInstance")
    return ctypes.windll.kernel32.GetLastError() != 183  # ERROR_ALREADY_EXISTS


# ------------------------------------------------------------------ health
def health(ca_cer: str, port: int | None) -> dict[str, Any]:
    if not IS_WINDOWS:
        return {"supported": False}
    return {
        "supported": True,
        "cert_installed": cert_installed(ca_cer),
        "proxy_set": proxy_is_ours(port),
        "autostart": autostart_enabled(),
        "shortcut": shortcuts_exist(),
        "firefox": firefox_status(),
        "previous_proxy": original_proxy_summary(),
    }


# ------------------------------------------------------------------ dashboard window (don't pile up stale ones)
_DASHBOARD_PID_FILE = "dashboard_proc.json"
_STILL_ACTIVE = 259  # Windows' own GetExitCodeProcess sentinel for "hasn't exited yet"
_PROCESS_QUERY_LIMITED_INFORMATION = 0x1000


def _dashboard_pid_path() -> str:
    return os.path.join(data_dir(), _DASHBOARD_PID_FILE)


def remember_dashboard_pid(pid: int) -> None:
    """Records the PID of the browser process just launched for the dashboard window, so the next
    time anything opens the dashboard (this process, a relaunched second instance, or the separate
    floating-widget process -- all three call _browser_app_window independently) can find this one
    and ask it to close first, rather than silently piling up another independent browser process
    next to one that's still running. Best-effort: a write failure just means the next launch won't
    know about this one, same as today."""
    try:
        atomic_write(_dashboard_pid_path(), json.dumps({"pid": pid}))
    except OSError:
        pass


def _pid_is_running(pid: int) -> bool:
    if not IS_WINDOWS:
        return False
    try:
        handle = ctypes.windll.kernel32.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not handle:
            return False  # no such process (already exited, or never existed)
        try:
            code = ctypes.c_ulong()
            ok = ctypes.windll.kernel32.GetExitCodeProcess(handle, ctypes.byref(code))
            return bool(ok) and code.value == _STILL_ACTIVE
        finally:
            ctypes.windll.kernel32.CloseHandle(handle)
    except Exception:
        return False


def close_window_by_pid(pid: int) -> bool:
    """Politely asks every visible top-level window owned by this process to close (WM_CLOSE -- the
    same message its own titlebar X sends), rather than killing the process outright. Returns
    whether any such window was found. Best-effort: any failure here is swallowed, same spirit as
    the rest of this module's Windows-integration helpers."""
    if not IS_WINDOWS:
        return False
    found: list[int] = []
    try:
        user32 = ctypes.windll.user32
        wndenumproc = ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p)

        def _enum(hwnd: int, _lparam: int) -> int:
            owner_pid = ctypes.c_ulong()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner_pid))
            if owner_pid.value == pid and user32.IsWindowVisible(hwnd):
                found.append(hwnd)
            return 1  # keep enumerating

        user32.EnumWindows(wndenumproc(_enum), 0)
        for hwnd in found:
            user32.PostMessageW(hwnd, 0x0010, 0, 0)  # WM_CLOSE
    except Exception:
        return False
    return bool(found)


def close_previous_dashboard_window() -> None:
    """Called right before opening a fresh dashboard window: if the last one we (or another Sentinel
    process) launched is still running, ask it to close first. Silently does nothing if there's no
    record of one, or it already exited on its own -- the common case."""
    if not IS_WINDOWS:
        return
    try:
        with open(_dashboard_pid_path(), "r", encoding="utf-8") as f:
            pid = int(json.load(f)["pid"])
    except (OSError, ValueError, KeyError, TypeError):
        return
    if _pid_is_running(pid):
        close_window_by_pid(pid)


# ------------------------------------------------------------------ Downloads folder (task backup)
_FOLDERID_DOWNLOADS = "{374DE290-123F-4565-9164-39C4925E467B}"  # a fixed, documented Windows constant, not ours to change


def downloads_dir() -> str:
    """The user's real Downloads folder. Asks Windows for it (SHGetKnownFolderPath) rather than
    assuming ~\\Downloads, since a user can -- and plenty do, e.g. via OneDrive's "Backup your
    folders" -- move Downloads somewhere else entirely; writing to the plain default in that case
    would silently create a second, wrong, never-seen Downloads folder. Falls back to the plain
    default (and is what non-Windows test runs get) if the lookup fails for any reason."""
    if IS_WINDOWS:
        try:
            class _GUID(ctypes.Structure):
                _fields_ = [("Data1", ctypes.c_ulong), ("Data2", ctypes.c_ushort), ("Data3", ctypes.c_ushort),
                            ("Data4", ctypes.c_ubyte * 8)]

            rfid = _GUID()
            ctypes.windll.ole32.CLSIDFromString(_FOLDERID_DOWNLOADS, ctypes.byref(rfid))
            path_ptr = ctypes.c_wchar_p()
            if ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(rfid), 0, 0, ctypes.byref(path_ptr)) == 0 and path_ptr.value:
                path = path_ptr.value
                ctypes.windll.ole32.CoTaskMemFree(path_ptr)
                return path
        except Exception:
            pass
    return os.path.join(os.path.expanduser("~"), "Downloads")
