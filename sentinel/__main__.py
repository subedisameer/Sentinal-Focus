import argparse
import json
import os
import sys

if sys.version_info < (3, 12):
    sys.exit("Sentinel needs Python 3.12 or newer (mitmproxy requires it).")

from . import __version__, winsys
from .edition import APP_NAME


def _remove_browser_policies() -> None:
    if winsys.IS_WINDOWS:
        from .browserlock import BrowserLock, WinRegistry
        BrowserLock(WinRegistry()).remove()


def _forget_protection_choice() -> None:
    """So the next normal launch (e.g. from autostart) doesn't quietly turn the proxy back on."""
    from .config import ConfigStore, data_dir
    store = ConfigStore(os.path.join(data_dir(), "config.json"))
    cfg = store.get()
    cfg["system"]["protection_enabled"] = False
    store.replace(cfg)


def _clean_system() -> tuple[bool, str]:
    """Every step needed to back Sentinel fully out of Windows' network/start-up integration.
    Shared by --uninstall (the older, console-only flag) and --uninstall-app (the GUI flow that
    Settings > Apps and uninstall.bat actually run). Returns remove_cert()'s own (ok, message),
    since both callers want to report that one specifically."""
    from .config import data_dir
    winsys.stop_other_instances()  # first: a still-running copy would otherwise just re-apply the proxy
    _remove_browser_policies()
    winsys.restore_proxy(force_off=True)
    cer = os.path.join(data_dir(), "ca", "mitmproxy-ca-cert.cer")
    ok, msg = winsys.remove_cert(cer)
    winsys.set_autostart(False)
    winsys.remove_shortcuts()
    winsys.firefox_enable(False)
    winsys.unregister_app()
    return ok, msg


def uninstall_app(quiet: bool) -> int:
    """The GUI uninstall flow: what Settings > Apps > Sentinel > Uninstall, and uninstall.bat, run."""
    if not quiet and not winsys.ask_user(f"Remove {APP_NAME} from this computer?"):
        return 0
    _clean_system()
    frozen = getattr(sys, "frozen", False)
    to_delete = []
    # Quiet mode (QuietUninstallString, used for scripted/unattended removal) has nobody to ask, so
    # it only undoes the system integration above and never deletes a file on its own -- safer to
    # leave data behind than to silently destroy it with no one there to say yes.
    if not quiet:
        from .config import data_dir
        if winsys.ask_user("Also delete your Sentinel settings and data?"):
            to_delete.append(data_dir())
        # Never offer to delete the source folder when running from source -- sys.executable there
        # is python.exe/pythonw.exe itself, not anything that belongs to this project.
        if frozen and winsys.ask_user("Also delete the Sentinel program files?"):
            to_delete.append(os.path.dirname(sys.executable))
    if to_delete:
        winsys.delete_later(to_delete)
    if not quiet:
        extra = " Its files will finish being removed in a few seconds." if to_delete else ""
        winsys.tell_user(f"{APP_NAME} has been uninstalled.{extra}")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="sentinel", description="Sentinel: system-wide page restyler and focus tool")
    ap.add_argument("--headless", action="store_true", help="run without the tray icon (for testing)")
    ap.add_argument("--repair", action="store_true", help="restore Windows proxy settings and exit")
    ap.add_argument("--uninstall", action="store_true", help="remove the certificate, proxy, start-up entry and Firefox setting")
    ap.add_argument("--shortcuts", action="store_true", help="create the Start menu and desktop shortcuts")
    ap.add_argument("--version", action="store_true")
    ap.add_argument("--widget", action="store_true", help=argparse.SUPPRESS)  # internal: see app.py's _start_widget()
    ap.add_argument("--register", action="store_true", help=argparse.SUPPRESS)  # internal: see install.bat
    ap.add_argument("--uninstall-app", action="store_true", help=argparse.SUPPRESS)  # internal: Settings > Apps, uninstall.bat
    ap.add_argument("--quiet", action="store_true", help=argparse.SUPPRESS)  # suppresses --uninstall-app's dialogs
    ap.add_argument("--pre-update", action="store_true", help=argparse.SUPPRESS)  # internal: see install.bat
    a = ap.parse_args(argv)

    if a.widget:
        # Not a user-facing mode: this is how the floating timer actually gets launched. It needs
        # to run as its own OS process (see widget.py's docstring for why), and re-invoking this
        # same executable with a flag is the one way to do that which works identically whether
        # Sentinel is running from source (python/pythonw) or as a compiled PyInstaller .exe, where
        # there's no separate interpreter to hand a "-m sentinel.widget" to.
        from . import widget
        widget.main()
        return 0
    if a.version:
        print(f"{APP_NAME} {__version__}")
        return 0
    if a.register:
        winsys.register_app()
        return 0
    if a.shortcuts:
        ok, msg = winsys.create_shortcuts(desktop=True)
        print("Shortcuts created: search for Sentinel in the Start menu." if ok else f"Could not create shortcuts: {msg}")
        return 0 if ok else 1
    if a.pre_update:
        # install.bat's first step, before touching anything else: get any already-running copy
        # (either edition, from source or compiled) fully out of the way -- killed, and with the
        # Windows proxy it had set put back the way it was -- so the moment it's gone there is no
        # window where the system is left pointed at a now-dead local proxy and offline. Unlike
        # --repair, this does NOT forget the user's "protection enabled" choice or remove browser
        # policies: it's meant to be invisible for a routine update, with the new version picking
        # the proxy back up itself within its first tick, exactly as it would on any normal start.
        winsys.stop_other_instances()
        winsys.restore_proxy(force_off=True)
        return 0
    if a.repair:
        _remove_browser_policies()
        winsys.restore_proxy(force_off=True)
        _forget_protection_choice()
        print("Network proxy settings restored.")
        print(f"{APP_NAME} will stay off on your next restart until you turn protection back on from its dashboard.")
        return 0
    if a.uninstall:
        from .config import data_dir
        ok, msg = _clean_system()
        print("Proxy restored, start-up entry and Firefox setting removed.")
        print("Certificate removed." if ok else f"Certificate NOT removed: {msg}")
        print(f"You can now delete the folder: {data_dir()}")
        return 0
    if a.uninstall_app:
        return uninstall_app(a.quiet)

    if not winsys.acquire_single_instance():
        # Another copy is running: open its dashboard instead of starting a second engine.
        from .config import data_dir
        try:
            with open(os.path.join(data_dir(), "session.json"), "r", encoding="utf-8") as f:
                url = json.load(f)["url"]
            from .app import _browser_app_window
            _browser_app_window(url)
        except (OSError, ValueError, KeyError):
            winsys.tell_user(f"{APP_NAME} (or the other Sentinel edition) is already running. Look for the shield in the tray, bottom right.")
        return 0

    from .app import App
    return App(headless=a.headless).run()


if __name__ == "__main__":
    sys.exit(main())
