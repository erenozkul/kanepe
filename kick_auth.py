"""Sign in to Kick from the control panel.

Kick's public OAuth API has no "followed channels" endpoint, so the kiosk needs
the website's own session cookie. Instead of making the user copy cookies out
of DevTools, this runs kick.com in a headless Chromium on the Pi and mirrors
it to the panel: the panel polls JPEG screenshots (CDP Page.captureScreenshot;
the screencast API sends no frames in headless mode) and
sends taps / text / keys back (CDP Input.*). The user signs in themselves
(including 2FA or a captcha); once a session_token cookie that works shows
up, it is handed to on_success and the browser is closed.
"""
import base64
import json
import shutil
import subprocess
import threading
import time
import urllib.parse
import urllib.request

import websocket  # websocket-client

PORT = 9224
VIEW_W, VIEW_H = 412, 800          # phone-sized viewport, fits the panel
IDLE_TIMEOUT = 600                 # close the browser after 10 min without input
UA = ("Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/147.0.0.0 Mobile Safari/537.36")
START_URL = "https://kick.com/"
_KEYS = {"Enter": 13, "Backspace": 8, "Tab": 9, "Escape": 27}


class KickLogin:
    def __init__(self, profile_dir, verify, on_success, env=None):
        """verify(session_token) -> bool checks the token against Kick;
        on_success(cookies: dict name->value) stores it."""
        self.profile = profile_dir
        self.verify, self.on_success, self.env = verify, on_success, env
        self.state, self.error = "idle", None
        self.frame, self.frame_no = None, 0
        self._proc = self._ws = None
        self._id = 0
        self._pending = {}
        self._send_lock = threading.Lock()
        self._last_input = self._frame_t = 0.0

    # -- CDP plumbing ------------------------------------------------------
    def _call(self, method, params=None, wait=True, timeout=8):
        with self._send_lock:
            self._id += 1
            mid = self._id
            ev = self._pending[mid] = [threading.Event(), None]
            self._ws.send(json.dumps({"id": mid, "method": method, "params": params or {}}))
        if not wait:
            return None
        ev[0].wait(timeout)
        self._pending.pop(mid, None)
        return ev[1]

    def _reader(self):
        try:
            while self._ws:
                m = json.loads(self._ws.recv())
                if "id" in m:
                    p = self._pending.get(m["id"])
                    if p:
                        p[1] = m.get("result")
                        p[0].set()
        except Exception:  # noqa: BLE001  (socket closed on stop)
            pass

    # -- lifecycle -----------------------------------------------------------
    def start(self):
        if self.state in ("starting", "running"):
            return
        self.stop()
        self.state, self.error, self.frame, self._frame_t = "starting", None, None, 0.0
        self._last_input = time.time()
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        try:
            self._proc = subprocess.Popen(
                [shutil.which("chromium") or "chromium", "--headless=new", f"--remote-debugging-port={PORT}",
                 "--remote-allow-origins=*", f"--user-data-dir={self.profile}", f"--user-agent={UA}",
                 f"--window-size={VIEW_W},{VIEW_H}", "--no-first-run", "--password-store=basic",
                 "--disable-features=Translate", "about:blank"],
                env=self.env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                start_new_session=True)
            ws_url = None
            for _ in range(60):
                time.sleep(0.25)
                try:
                    with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/json", timeout=2) as r:
                        pages = [t for t in json.load(r) if t.get("type") == "page"]
                    if pages:
                        ws_url = pages[0]["webSocketDebuggerUrl"]
                        break
                except OSError:
                    continue
            if not ws_url:
                raise RuntimeError("browser did not start")
            self._ws = websocket.create_connection(ws_url, timeout=None, suppress_origin=True)
            threading.Thread(target=self._reader, daemon=True).start()
            self._call("Network.enable")
            self._call("Page.enable")
            self._call("Emulation.setDeviceMetricsOverride",
                       {"width": VIEW_W, "height": VIEW_H, "deviceScaleFactor": 2, "mobile": True})
            self._call("Emulation.setTouchEmulationEnabled", {"enabled": True, "maxTouchPoints": 5})
            self._call("Page.navigate", {"url": START_URL})
            self.state = "running"
            self._watch()
        except Exception as e:  # noqa: BLE001
            self.error = str(e)
            self.state = "error"
            self.stop(keep_state=True)

    def _watch(self):
        """Poll cookies until a working session_token appears."""
        tried = None
        while self.state == "running":
            time.sleep(2)
            if time.time() - self._last_input > IDLE_TIMEOUT:
                self.stop()
                return
            res = self._call("Network.getCookies", {"urls": ["https://kick.com/"]}) or {}
            ck = {c["name"]: c["value"] for c in res.get("cookies", [])}
            tok = ck.get("session_token")
            if tok and tok != tried:
                tried = tok
                if self.verify(urllib.parse.unquote(tok)):
                    self.on_success(ck)
                    self.state = "done"
                    self.stop(keep_state=True)
                    return

    def stop(self, keep_state=False):
        ws, self._ws = self._ws, None
        if ws:
            try:
                ws.close()
            except Exception:  # noqa: BLE001
                pass
        if self._proc:
            self._proc.terminate()
            try:
                self._proc.wait(5)
            except subprocess.TimeoutExpired:
                self._proc.kill()
            self._proc = None
        if not keep_state:
            self.state = "idle"

    # -- input from the panel ------------------------------------------------
    def input(self, ev):
        """ev: {"type": "tap", "x": 0..1, "y": 0..1} | {"type": "text", "text": str}
        | {"type": "key", "key": "Enter"|"Backspace"|"Tab"|"Escape"}
        | {"type": "scroll", "x", "y", "dy": pixels}"""
        if self.state != "running":
            return False
        self._last_input = time.time()
        t = ev.get("type")
        if t == "tap":
            pt = [{"x": float(ev["x"]) * VIEW_W, "y": float(ev["y"]) * VIEW_H}]
            self._call("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": pt})
            self._call("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})
        elif t == "text":
            self._call("Input.insertText", {"text": str(ev.get("text", ""))[:500]})
        elif t == "key" and ev.get("key") in _KEYS:
            k = ev["key"]
            base = {"key": k, "code": k, "windowsVirtualKeyCode": _KEYS[k]}
            self._call("Input.dispatchKeyEvent", {"type": "rawKeyDown", **base,
                                                  **({"text": "\r"} if k == "Enter" else {})})
            if k == "Enter":
                self._call("Input.dispatchKeyEvent", {"type": "char", "text": "\r", **base})
            self._call("Input.dispatchKeyEvent", {"type": "keyUp", **base})
        elif t == "scroll":
            self._call("Input.dispatchMouseEvent", {
                "type": "mouseWheel", "x": float(ev.get("x", .5)) * VIEW_W,
                "y": float(ev.get("y", .5)) * VIEW_H, "deltaX": 0, "deltaY": float(ev.get("dy", 0))})
        else:
            return False
        return True

    def get_frame(self):
        """Latest JPEG of the page; re-captured at most every 250 ms."""
        if self.state == "running" and time.time() - self._frame_t > 0.25:
            self._frame_t = time.time()
            r = self._call("Page.captureScreenshot", {"format": "jpeg", "quality": 70}, timeout=5)
            if r and r.get("data"):
                self.frame = base64.b64decode(r["data"])
                self.frame_no += 1
        return self.frame

    def status(self):
        return {"state": self.state, "error": self.error, "frame": self.frame_no,
                "width": VIEW_W, "height": VIEW_H}

