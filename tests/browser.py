"""A headless Chrome with a profile of its own, driven over its debugging protocol. Nothing to install but Chrome"""
import base64
import itertools
import ctypes
import json
import os
import shutil
import signal
import socket
import struct
import subprocess
import tempfile
import time
import urllib.request

CHROME = next(filter(None, map(shutil.which, ("google-chrome", "chromium", "chromium-browser"))), None)
KEYS = {"ArrowLeft": 37, "ArrowRight": 39, "ArrowUp": 38, "ArrowDown": 40, "Home": 36, "End": 35, "Delete": 46, "Escape": 27, " ": 32, "Tab": 9, "Enter": 13}


class Browser:
    def __init__(self, url, size=(1440, 900)):
        self.profile = tempfile.mkdtemp(prefix="instant-chrome-")
        self.process = subprocess.Popen([CHROME, "--headless=new", f"--user-data-dir={self.profile}", "--remote-debugging-port=0", "--no-first-run", "--no-default-browser-check",
                                         "--disable-background-networking", "--disable-component-update", "--disable-sync", "--mute-audio", "--autoplay-policy=no-user-gesture-required",
                                         "--use-angle=swiftshader", "--enable-unsafe-swiftshader", f"--window-size={size[0]},{size[1]}", "about:blank"],
                                        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True,
                                        preexec_fn=lambda: ctypes.CDLL(None).prctl(1, signal.SIGTERM))       # ends when the test is killed
        try:
            file, end = os.path.join(self.profile, "DevToolsActivePort"), time.time() + 30
            while not (os.path.exists(file) and open(file).read().count("\n")):
                if time.time() > end or self.process.poll() is not None:
                    raise RuntimeError("Chrome does not start")
                time.sleep(.1)
            port = int(open(file).readline())
            page = next(t for t in json.load(urllib.request.urlopen(f"http://127.0.0.1:{port}/json")) if t["type"] == "page")
            self.socket = socket.create_connection(("127.0.0.1", port), timeout=60)
            path = page["webSocketDebuggerUrl"].split(str(port), 1)[1]
            self.socket.sendall(f"GET {path} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: {base64.b64encode(os.urandom(16)).decode()}\r\nSec-WebSocket-Version: 13\r\n\r\n".encode())
            self.stream = self.socket.makefile("rb")
            while self.stream.readline().strip():
                pass
            self.ids, self.errors, self.requests = itertools.count(1), [], []        # errors: of the page's script
            for d in ("Page", "Runtime", "Network", "Log"):
                self.call(d + ".enable")
            self.call("Emulation.setDeviceMetricsOverride", width=size[0], height=size[1], deviceScaleFactor=1, mobile=False)
            self.call("Page.navigate", url=url)
        except BaseException:
            self.close()
            raise

    def close(self):
        try:
            os.killpg(self.process.pid, signal.SIGTERM)
            self.process.wait(10)
        except ProcessLookupError:
            pass
        except subprocess.TimeoutExpired:
            os.killpg(self.process.pid, signal.SIGKILL)
            self.process.wait()
        shutil.rmtree(self.profile, ignore_errors=True)

    __enter__ = lambda self: self
    __exit__ = lambda self, *_: self.close()

    def call(self, method, **params):
        n = next(self.ids)
        data, mask = json.dumps({"id": n, "method": method, "params": params}).encode(), os.urandom(4)
        head = struct.pack("!BB", 129, 128 | len(data)) if len(data) < 126 else struct.pack("!BBH", 129, 254, len(data)) if len(data) < 65536 else struct.pack("!BBQ", 129, 255, len(data))
        self.socket.sendall(head + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(data)))
        while True:
            m = self._read()
            if m.get("id") == n:
                if "error" in m:
                    raise RuntimeError(m["error"]["message"])
                return m["result"]
            if m.get("method") == "Runtime.exceptionThrown":
                d = m["params"]["exceptionDetails"]
                self.errors.append(d.get("exception", {}).get("description") or d["text"])
            if m.get("method") == "Network.requestWillBeSent":
                self.requests.append(m["params"]["request"]["url"])

    def _read(self):
        whole = b""
        while True:
            a, b = self.stream.read(2)
            n = b & 127
            n = struct.unpack("!H", self.stream.read(2))[0] if n == 126 else struct.unpack("!Q", self.stream.read(8))[0] if n == 127 else n
            data = self.stream.read(n)
            if a & 15 > 2:                       # ping and the like
                continue
            whole += data
            if a & 128:
                return json.loads(whole)

    def js(self, code):
        """The value of an expression, or of the promise it gives"""
        r = self.call("Runtime.evaluate", expression=code, awaitPromise=True, returnByValue=True, userGesture=True)
        if "exceptionDetails" in r:
            raise RuntimeError(r["exceptionDetails"].get("exception", {}).get("description", "error in the page"))
        return r["result"].get("value")

    def wait(self, code, seconds=20):
        end = time.time() + seconds
        while True:
            try:
                if v := self.js(f"Promise.resolve({code}).then(v=>v instanceof Node||v)"):
                    return v
            except RuntimeError as e:            # the page's scripts are not there yet
                if "ReferenceError" not in str(e) and "TypeError" not in str(e) or time.time() > end:
                    raise
            if time.time() > end:
                raise TimeoutError(f"{code}; the page says {self.js('document.body.innerText')[:300]!r}, errors {self.errors}")
            time.sleep(.1)

    def middle(self, selector):
        p = self.js(f"(e=>{{if(!e)return null;e.scrollIntoView({{block:'nearest'}});const r=e.getBoundingClientRect(),x=r.x+r.width/2,y=r.y+r.height/2,t=document.elementFromPoint(x,y);"
                    f"return[x,y,r.width>0&&!!t&&(e.contains(t)||t.contains(e)),t&&t.outerHTML.slice(0,80)]}})(document.querySelector({json.dumps(selector)}))")
        if not p or not p[2]:
            raise RuntimeError(f"{selector} cannot be clicked: {p}")
        return p[:2]

    def mouse(self, kind, x, y, **more):
        self.call("Input.dispatchMouseEvent", type=kind, x=x, y=y, **more)

    def click(self, selector):
        x, y = self.middle(selector)
        self.drag((x, y), (x, y), 0)

    def drag(self, a, b, steps=8, pause=0.):
        self.mouse("mouseMoved", *a)
        self.mouse("mousePressed", *a, button="left", buttons=1, clickCount=1)
        for i in range(1, steps + 1):
            self.mouse("mouseMoved", *(p + (q - p) * i / steps for p, q in zip(a, b)), button="left", buttons=1)
            time.sleep(pause)
        self.mouse("mouseReleased", *b, button="left", clickCount=1)

    def key(self, name, shift=False):
        text = {"text": "\r" if name == "Enter" else name} if len(name) == 1 or name == "Enter" else {}
        for kind in ("keyDown", "keyUp"):
            self.call("Input.dispatchKeyEvent", type=kind, key=name, code="Space" if name == " " else name, windowsVirtualKeyCode=KEYS.get(name) or ord(name.upper()), modifiers=8 * shift, **(text if kind == "keyDown" else {}))

    def choose(self, selector, value):
        """In a list, a box or a slider, with the events a person's choice sends"""
        self.js(f"(e=>{{if(e.disabled)throw Error('disabled');if(e.type==='checkbox'){{if(e.checked!=={json.dumps(value)})e.click();return}}e.focus();e.value={json.dumps(value)};"
                f"if(e.value!==String({json.dumps(value)}))throw Error('no such choice');for(const t of['input','change'])e.dispatchEvent(new Event(t,{{bubbles:true}}))}})(document.querySelector({json.dumps(selector)}))")

    def shot(self, path):
        with open(path, "wb") as f:
            f.write(base64.b64decode(self.call("Page.captureScreenshot", format="png")["data"]))
