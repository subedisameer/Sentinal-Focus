"""Optional second layer for Chromium browsers: Windows browser policies written under the current user.

* Force Edge, Chrome and Brave to use Sentinel's proxy, even if something else changes the system proxy.
* Optionally turn off InPrivate / Incognito windows (they otherwise follow the same proxy, but some people prefer them gone).

Rules that keep this safe: we only ever write values that do not already exist, we remember exactly what we wrote
(and what was there before), and we restore it on exit, repair or uninstall. We never touch machine-wide policy.
"""
from __future__ import annotations

import json
import os
from typing import Any, Protocol

from .config import atomic_write, data_dir

REG_SZ, REG_DWORD = 1, 4
BROWSERS = {
    "Microsoft Edge": (r"SOFTWARE\Policies\Microsoft\Edge", "InPrivateModeAvailability"),
    "Google Chrome": (r"SOFTWARE\Policies\Google\Chrome", "IncognitoModeAvailability"),
    "Brave": (r"SOFTWARE\Policies\BraveSoftware\Brave", "IncognitoModeAvailability"),
}


class Registry(Protocol):
    def get(self, path: str, name: str) -> tuple[Any, int] | None: ...
    def get_machine(self, path: str, name: str) -> tuple[Any, int] | None: ...
    def set(self, path: str, name: str, value: Any, typ: int) -> None: ...
    def delete(self, path: str, name: str) -> None: ...


class WinRegistry:
    """HKEY_CURRENT_USER backend (read-only peek at HKEY_LOCAL_MACHINE to detect organisation policy)."""

    def _get(self, hive: Any, path: str, name: str) -> tuple[Any, int] | None:
        import winreg
        try:
            with winreg.OpenKey(hive, path) as k:
                v, t = winreg.QueryValueEx(k, name)
                return v, t
        except OSError:
            return None

    def get(self, path: str, name: str) -> tuple[Any, int] | None:
        import winreg
        return self._get(winreg.HKEY_CURRENT_USER, path, name)

    def get_machine(self, path: str, name: str) -> tuple[Any, int] | None:
        import winreg
        return self._get(winreg.HKEY_LOCAL_MACHINE, path, name)

    def set(self, path: str, name: str, value: Any, typ: int) -> None:
        import winreg
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, path, 0, winreg.KEY_SET_VALUE) as k:
            winreg.SetValueEx(k, name, 0, typ, value)

    def delete(self, path: str, name: str) -> None:
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path, 0, winreg.KEY_SET_VALUE | winreg.KEY_READ) as k:
                winreg.DeleteValue(k, name)
                try:
                    winreg.EnumValue(k, 0)
                    return
                except OSError:
                    pass
        except OSError:
            return
        try:  # remove the key only if we left it empty
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, path)
        except OSError:
            pass


def desired(port: int, lock_proxy: bool, block_private: bool) -> dict[tuple[str, str], tuple[Any, int]]:
    want: dict[tuple[str, str], tuple[Any, int]] = {}
    for _name, (path, private_key) in BROWSERS.items():
        if lock_proxy:
            want[(path, "ProxyMode")] = ("fixed_servers", REG_SZ)
            want[(path, "ProxyServer")] = (f"127.0.0.1:{port}", REG_SZ)
            want[(path, "ProxyBypassList")] = ("<local>", REG_SZ)
        if block_private:
            want[(path, private_key)] = (1, REG_DWORD)
    return want


class BrowserLock:
    def __init__(self, reg: Registry, state_path: str | None = None):
        self.reg = reg
        self.state_path = state_path or os.path.join(data_dir(), "browser_policies.json")

    def _load(self) -> dict[str, dict[str, Any]]:
        try:
            with open(self.state_path, "r", encoding="utf-8") as f:
                d = json.load(f)
            return d if isinstance(d, dict) else {}
        except (OSError, ValueError):
            return {}

    def _save(self, state: dict[str, dict[str, Any]]) -> None:
        if state:
            atomic_write(self.state_path, json.dumps(state))
        else:
            try:
                os.unlink(self.state_path)
            except OSError:
                pass

    @staticmethod
    def _k(path: str, name: str) -> str:
        return f"{path}||{name}"

    def apply(self, port: int, lock_proxy: bool, block_private: bool) -> dict[str, list[str]]:
        want = desired(port, lock_proxy, block_private)
        state = self._load()
        report: dict[str, list[str]] = {"applied": [], "skipped": [], "overridden": []}
        for (path, name), (value, typ) in want.items():
            key = self._k(path, name)
            cur = self.reg.get(path, name)
            if key in state:  # ours already: keep it current
                if cur is None or cur[0] != value:
                    self.reg.set(path, name, value, typ)
                report["applied"].append(key)
            elif cur is None:
                self.reg.set(path, name, value, typ)
                state[key] = {"path": path, "name": name, "prior": None}
                report["applied"].append(key)
            elif cur[0] == value:
                continue  # already exactly right; somebody else's, leave it alone
            else:
                report["skipped"].append(key)  # a different value exists: never overwrite it
            if self.reg.get_machine(path, name) is not None:
                report["overridden"].append(key)  # machine policy wins over ours
        for key in [k for k in state if k not in {self._k(p, n) for (p, n) in want}]:
            self._restore(state.pop(key))
        self._save(state)
        return report

    def _restore(self, entry: dict[str, Any]) -> None:
        path, name, prior = entry["path"], entry["name"], entry.get("prior")
        if prior is None:
            self.reg.delete(path, name)
        else:
            self.reg.set(path, name, prior[0], prior[1])

    def remove(self) -> None:
        state = self._load()
        for entry in state.values():
            try:
                self._restore(entry)
            except Exception:
                pass
        self._save({})

    def active(self) -> bool:
        return bool(self._load())
