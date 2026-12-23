"""A dedicated Chromium profile on a non-input Win32 desktop."""

import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import socket
import struct
import subprocess
import time

from cdp import CDP, CdpError, get_json
from isolation import DESKTOP_NAME, IsolatedDesktop, browser_windows, input_desktop_name

ROOT = Path(os.environ.get("DEEPSEEK_BRIDGE_ROOT",
                          str(Path(os.environ.get("LOCALAPPDATA", Path.home())) / "DeepSeekWebBridge")))
STATE = ROOT / "_bridge"
PROFILE = STATE / "browser-profile"
CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def listeners(pid):
    """Return loopback TCP listeners belonging to one verified browser process."""
    api = ctypes.WinDLL("iphlpapi", use_last_error=True).GetExtendedTcpTable
    api.argtypes = [ctypes.c_void_p, ctypes.POINTER(wintypes.DWORD), wintypes.BOOL,
                    wintypes.ULONG, ctypes.c_int, wintypes.ULONG]
    api.restype = wintypes.DWORD
    size = wintypes.DWORD()
    api(None, ctypes.byref(size), False, socket.AF_INET, 3, 0)
    buf = ctypes.create_string_buffer(size.value)
    if api(buf, ctypes.byref(size), False, socket.AF_INET, 3, 0):
        raise CdpError("Cannot inspect the local browser listener.")
    count = struct.unpack_from("<I", buf, 0)[0]
    ports = []
    for index in range(count):
        state, addr, port, _, _, owner = struct.unpack_from("<6I", buf, 4 + index * 24)
        if state == 2 and owner == pid and socket.inet_ntoa(struct.pack("<I", addr)) == "127.0.0.1":
            ports.append(socket.ntohs(port & 0xFFFF))
    return ports


def chrome():
    override = os.environ.get("DEEPSEEK_CHROME_EXE")
    if override and Path(override).is_file():
        return Path(override)
    for directory in (os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)")):
        if directory:
            path = Path(directory) / "Google" / "Chrome" / "Application" / "chrome.exe"
            if path.is_file():
                return path
    raise CdpError("Chrome not found. Install Chrome or set DEEPSEEK_CHROME_EXE.")


def profile_processes():
    """Inspect only PIDs whose command line identifies the dedicated profile."""
    env = dict(os.environ, DEEPSEEK_PROFILE_MATCH=str(PROFILE.resolve()))
    script = r"""
    $p = $env:DEEPSEEK_PROFILE_MATCH
    @(Get-CimInstance Win32_Process -Filter "Name='chrome.exe'" |
      Where-Object { $_.CommandLine -and $_.CommandLine.IndexOf("--user-data-dir=", [StringComparison]::OrdinalIgnoreCase) -ge 0 -and
        $_.CommandLine.IndexOf($p, [StringComparison]::OrdinalIgnoreCase) -ge 0 } |
      Select-Object -ExpandProperty ProcessId) | ConvertTo-Json -Compress
    """
    out = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
                         env=env, capture_output=True, text=True, timeout=15,
                         creationflags=CREATE_NO_WINDOW, check=True).stdout.strip()
    result = json.loads(out) if out else []
    return result if isinstance(result, list) else [result]


def browser_args(port):
    PROFILE.mkdir(parents=True, exist_ok=True)
    return [str(chrome()), "--user-data-dir=" + str(PROFILE.resolve()),
            "--remote-debugging-address=127.0.0.1", f"--remote-debugging-port={port}",
            "--no-first-run", "--no-default-browser-check", "--disable-background-mode",
            "--force-renderer-accessibility", "https://chat.deepseek.com/"]


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def connect_app():
    if input_desktop_name() == DESKTOP_NAME:
        raise CdpError("The dedicated DeepSeek desktop is visible; refusing automation.")
    windows = browser_windows(DESKTOP_NAME)
    if not windows:
        if profile_processes():
            raise CdpError("The dedicated Chrome profile is open outside the isolated desktop. Complete or close its authorization window.")
        port = free_port()
        with IsolatedDesktop() as desk:
            process = desk.launch(browser_args(port), chrome().parent)
            process.close()
            for _ in range(70):
                time.sleep(0.3)
                windows = browser_windows(DESKTOP_NAME)
                if len(windows) == 1 and port in listeners(windows[0]["pid"]):
                    try:
                        return Browser(port, windows[0])
                    except (OSError, ValueError, CdpError):
                        continue
        raise CdpError("The dedicated browser did not become ready.")
    if len(windows) != 1:
        raise CdpError("Expected one dedicated isolated Chrome window.")
    for port in listeners(windows[0]["pid"]):
        try:
            if get_json(port, "/json/version").get("Protocol-Version"):
                return Browser(port, windows[0])
        except (OSError, ValueError, CdpError):
            continue
    raise CdpError("The dedicated browser's DevTools listener was not found.")


def clean(value):
    return (value or "").replace("\ufeff", "").replace("\u00a0", " ").replace("\r\n", "\n").strip()


class Browser:
    def __init__(self, port, identity):
        self.port = port
        self.identity = identity
        self.cdp = CDP(port)

    def verify(self):
        if input_desktop_name() == DESKTOP_NAME or browser_windows(DESKTOP_NAME) != [self.identity]:
            raise CdpError("The dedicated browser is visible or changed.")

    def js(self, expression):
        self.verify()
        return self.cdp.evaluate(expression)

    def action(self, body):
        return self.js("(() => {" + HELPERS + body + "})()")

    def until(self, body, seconds=15, description="the requested page state"):
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            if self.action(body):
                return
            time.sleep(0.25)
        raise CdpError("DeepSeek did not confirm " + description + ".")

    def status(self):
        return self.action("""return {path:location.pathname,
            ready:!!input()&&!location.pathname.includes('sign_in'),
            deep_think:setting('深度思考','DeepThink')?.getAttribute('aria-pressed')==='true',
            smart_search:setting('智能搜索','Search','联网搜索')?.getAttribute('aria-pressed')==='true',
            options_available:!!setting('深度思考','DeepThink')&&!!setting('智能搜索','Search','联网搜索'),
            busy:isBusy()};""")

    def set_option(self, labels, value):
        args = ",".join(json.dumps(label, ensure_ascii=False) for label in labels)
        wanted = json.dumps(str(value).lower())
        self.action(f"""const b=setting({args});if(!b)throw Error('Unavailable option');
            if(b.getAttribute('aria-pressed')!=={wanted})b.click();return true;""")
        self.until(f"return setting({args})?.getAttribute('aria-pressed')==={wanted};",
                   description=labels[0] + " selection")

    def verify_options(self, deep_think, smart_search):
        a = json.dumps(str(deep_think).lower())
        b = json.dumps(str(smart_search).lower())
        return f"""setting('深度思考','DeepThink')?.getAttribute('aria-pressed')==={a}&&
            setting('智能搜索','Search','联网搜索')?.getAttribute('aria-pressed')==={b}"""

    def submit(self, prompt, deep_think, smart_search, before_send):
        current = self.status()
        if not current["ready"]:
            raise CdpError("DeepSeek needs login or user verification in the dedicated profile.")
        if current["busy"]:
            raise CdpError("A DeepSeek response is still running.")
        if self.action("return !!input()?.value.trim();"):
            raise CdpError("An unsent draft remains; it was preserved.")
        prior = self.read()["identity"]
        # Use the official homepage and its normal chat UI, never a private API.
        self.verify()
        self.cdp.request("Page.navigate", {"url": "https://chat.deepseek.com/"})
        deadline = time.monotonic() + 20
        while True:
            try:
                if self.action("return location.pathname==='/'&&!!input()&&!input().value&&"
                               "!document.querySelector('.ds-message')&&!!send()?.classList.contains('ds-button--disabled');"):
                    break
            except CdpError:
                pass
            if time.monotonic() >= deadline:
                raise CdpError("A fresh, signed-in DeepSeek conversation could not be verified.")
            time.sleep(0.25)
        self.set_option(("深度思考", "DeepThink"), deep_think)
        self.set_option(("智能搜索", "Search", "联网搜索"), smart_search)
        self.action("const e=input();e.focus();e.select();return document.activeElement===e;")
        self.verify()
        self.cdp.request("Input.insertText", {"text": prompt})
        wanted = json.dumps(clean(prompt), ensure_ascii=False)
        options = self.verify_options(deep_think, smart_search)
        self.until(f"return normalize(input()?.value)==={wanted}&&!!send()&&!send().classList.contains('ds-button--disabled')&&({options});",
                   description="the complete prompt, both options and enabled Send button")
        before_send(prior)
        self.action(f"""const s=send();if(!s||s.classList.contains('ds-button--disabled')||
            normalize(input()?.value)!=={wanted}||!({options}))throw Error('Composer changed');
            s.click();return true;""")

    def recover_prepared(self, prompt):
        if self.status()["busy"]:
            return False
        draft = self.action("return normalize(input()?.value);")
        if not draft:
            return True
        if draft != clean(prompt):
            raise CdpError("An unrelated draft remains; it was preserved.")
        self.action("const e=input();e.focus();e.select();return true;")
        self.verify()
        self.cdp.request("Input.dispatchKeyEvent", {
            "type": "keyDown", "key": "Backspace", "code": "Backspace",
            "windowsVirtualKeyCode": 8, "nativeVirtualKeyCode": 8,
        })
        self.cdp.request("Input.dispatchKeyEvent", {
            "type": "keyUp", "key": "Backspace", "code": "Backspace",
            "windowsVirtualKeyCode": 8, "nativeVirtualKeyCode": 8,
        })
        self.until("return !normalize(input()?.value)&&!!send()?.classList.contains('ds-button--disabled');",
                   description="removal of this job's interrupted unsent draft")
        return True

    def read(self):
        return self.action(r"""const messages=[...document.querySelectorAll('.ds-message')];
            const last=messages.at(-1);
            const assistant=last&&!last.classList.contains('d29f3d7d')?last:null;
            const user=(assistant?messages.at(-2):last);
            const answer=assistant?.querySelector('.ds-assistant-message-main-content');
            const footer=completeFooter(assistant);
            const identity=location.pathname.match(/^\/a\/chat\/s\/[^/]+$/)?location.pathname:null;
            const errorText=normalize(answer?.innerText||assistant?.innerText);
            const error=/^(服务器繁忙|系统繁忙|系统超时|网络错误|服务暂时不可用|抱歉，服务器繁忙|Server is busy|Something went wrong)[。.!，,\s]?.{0,90}$/i.test(errorText)?errorText:null;
            const links=[...answer?.querySelectorAll('a[href]')||[]].map(e=>({title:normalize(e.innerText)||e.href,url:e.href}))
                .filter(x=>/^https?:\/\//i.test(x.url)).slice(0,50);
            return {identity,prompt:user?.classList.contains('d29f3d7d')?normalize(user.innerText):'',
              answer:answer?.innerText||'',complete:!!footer&&!isBusy(),busy:isBusy(),error,links};""")

    def stop(self):
        return self.action("""const s=send();if(!s||!isBusy()||!s.querySelector('svg rect'))return false;
            s.click();return true;""")

    def close(self):
        self.cdp.__exit__()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()


HELPERS = r"""
const visible=e=>!!e&&(e.offsetWidth||e.offsetHeight||e.getClientRects().length);
const normalize=v=>(v||'').replace(/\ufeff/g,'').replace(/\xa0/g,' ').replace(/\r\n/g,'\n').trim();
const input=()=>[...document.querySelectorAll('textarea')].find(e=>visible(e)&&
    (e.placeholder?.includes('DeepSeek')||e.name==='search'));
const send=()=>{let p=input();while(p&&!p.querySelector('[role=button].ds-button--primary.ds-button--circle'))p=p.parentElement;
    return p?.querySelector('[role=button].ds-button--primary.ds-button--circle');};
const setting=(...names)=>[...document.querySelectorAll('.ds-toggle-button[aria-pressed]')]
    .find(e=>visible(e)&&names.includes(e.innerText.trim()));
const completeFooter=(e)=>e?.parentElement?.querySelector('[aria-label="朗读"],[aria-label="Read aloud"],[aria-label="本轮消耗额度"]');
const isBusy=()=>{const s=send();return !!s&&!s.classList.contains('ds-button--disabled')&&
    (!input()?.value?.trim()||!!s.querySelector('svg rect'));};
"""
