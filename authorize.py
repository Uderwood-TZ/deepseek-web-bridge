"""Open a dedicated DeepSeek login window, then return it to isolation."""

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import time


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("start", "finish"))
    parser.add_argument("--output-root", type=Path)
    args = parser.parse_args()
    if args.output_root:
        os.environ["DEEPSEEK_BRIDGE_ROOT"] = str(args.output_root.resolve())
    sys.path.insert(0, str(Path(__file__).resolve().parent / "plugins" / "deepseek-web"))
    import browser
    from cdp import CDP, CdpError
    from isolation import browser_windows, DESKTOP_NAME
    import server

    marker = browser.STATE / "authorization.json"
    browser.STATE.mkdir(parents=True, exist_ok=True)

    def wait_closed():
        deadline = time.monotonic() + 15
        while browser.profile_processes() and time.monotonic() < deadline:
            time.sleep(0.4)
        if browser.profile_processes():
            raise RuntimeError("The dedicated profile is still open. Close that profile before restarting.")

    if args.action == "start":
        with server.ui_lock() as acquired:
            if not acquired or server.next_job():
                raise RuntimeError("DeepSeek has active or queued bridge tasks. Finish them before signing in.")
            if browser_windows(DESKTOP_NAME):
                with browser.connect_app() as app:
                    try:
                        app.cdp.request("Browser.close")
                    except CdpError:
                        pass
                wait_closed()
            if browser.profile_processes():
                raise RuntimeError("The dedicated authorization profile is already open.")
            port = browser.free_port()
            # Explicit CLI action: this is the only deliberately visible window.
            subprocess.Popen(browser.browser_args(port))
            marker.write_text(json.dumps({"port": port}), encoding="utf-8")
            print("Complete sign-in in the dedicated window, then run authorize.py finish.")
        return

    with server.ui_lock() as acquired:
        if not acquired:
            raise RuntimeError("Another DeepSeek bridge action is active.")
        port = json.loads(marker.read_text(encoding="utf-8"))["port"]
        owners = [pid for pid in browser.profile_processes() if port in browser.listeners(pid)]
        if len(owners) != 1:
            raise RuntimeError("Could not verify the dedicated authorization browser.")
        with CDP(port) as client:
            ready = client.evaluate("""location.pathname!='/sign_in'&&
                !!document.querySelector('textarea[placeholder*="DeepSeek"]')""")
            if not ready:
                raise RuntimeError("Sign-in is not yet complete. The dedicated window remains open.")
            try:
                client.request("Browser.close")
            except CdpError:
                pass
        wait_closed()
        deadline = time.monotonic() + 25
        while time.monotonic() < deadline:
            try:
                with browser.connect_app() as app:
                    result = app.status()
                    if result["ready"]:
                        marker.unlink(missing_ok=True)
                        print(json.dumps({**result, "isolated": True}, ensure_ascii=False))
                        return
            except CdpError:
                pass
            time.sleep(1)
        raise RuntimeError("The isolated signed-in page did not become ready.")


if __name__ == "__main__":
    main()
