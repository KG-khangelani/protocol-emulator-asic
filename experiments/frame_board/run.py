"""Run a suite on a public Tiny Tapeout FPGA board and judge it here.

    python3 -m experiments.frame_board.run --board fpga-1 --suite full --out build/frame_board/fpga-1

Needs `websockets` 15 or later. Uses a board only if nobody is connected and its idle
display is on. The test runs in the controller's RAM. The idle display is put back at the end.
"""
import argparse
import binascii
import gzip
import hashlib
import json
import re
import subprocess
import sys
import time
import zlib
from datetime import datetime, timezone
from http.cookiejar import CookieJar
from pathlib import Path
from urllib.request import HTTPCookieProcessor, Request, build_opener
from uuid import uuid4

from experiments.frame_board import check, plan

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SITE = "https://tinytapeout.fpgas.online"
AGENT = "fpga-frame-bench/1.0"
# The site keeps a visitor's design, but a board on the bundled factory test gets its idle display
# back after a quiet minute. So that is how the board is handed back.
IDLE, HAND_BACK = "idle_display", "tt_um_factory_test"


def require(ok, message):
    if not ok: raise RuntimeError(message)


def now(): return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Site:
    """The board page's own API."""
    def __init__(self, board):
        self.page, self.api = f"{SITE}/board/{board}/", f"{SITE}/api/board/{board}"
        self.jar = CookieJar(); self.http = build_opener(HTTPCookieProcessor(self.jar))
        with self.http.open(Request(self.page, headers={"User-Agent": AGENT}), timeout=20) as r:
            require(b"Upload your own bitstream" in r.read(), "no public upload form")
        self.token = next(c.value for c in self.jar if c.name == "csrftoken")

    def ask(self, url, body=None, kind="application/json"):
        h = {"User-Agent": AGENT}
        if body is not None: h.update({"Origin": SITE, "Referer": self.page, "X-CSRFToken": self.token, "Content-Type": kind})
        with self.http.open(Request(url, data=body, headers=h), timeout=180) as r: return json.loads(r.read())

    def status(self): return self.ask(self.page + "status.json")
    def designs(self): return self.ask(self.api + "/designs")
    def enable(self, name): return self.ask(f"{self.api}/designs/{name}/enable", b"{}")

    def upload(self, name, image):
        mark = "bench" + uuid4().hex
        head = (f'--{mark}\r\nContent-Disposition: form-data; name="name"\r\n\r\n{name}\r\n--{mark}\r\nContent-Disposition: '
                f'form-data; name="file"; filename="{name}.bin"\r\nContent-Type: application/octet-stream\r\n\r\n').encode()
        return self.ask(self.api + "/bitstream", head + image + f"\r\n--{mark}--\r\n".encode(), "multipart/form-data; boundary=" + mark)


def parts(suite):
    """Pieces of source, compiled one after the other to save the controller's memory."""
    script = json.dumps(suite.steps, separators=(",", ":")).encode()
    packed = binascii.b2a_base64(zlib.compress(script, 9, 10), newline=False).decode()
    rows = "\n".join(f'    "{packed[i:i + 200]}"' for i in range(0, len(packed), 200))
    last = (f"import deflate, io\nPACKED = binascii.a2b_base64(\n{rows})\nassert binascii.crc32(PACKED) == "
            f"{binascii.crc32(binascii.a2b_base64(packed))}\nSCRIPT = json.load(deflate.DeflateIO(io.BytesIO(PACKED), deflate.ZLIB))\n"
            "del PACKED\ngc.collect()\nmain()\n")
    return [(f / n).read_text().encode() for f in (HERE, suite.folder) if f for n in ("on_board.py", "suite.py")] + [last.encode()]


class Terminal:
    """The board's MicroPython prompt in raw mode."""
    def __init__(self, ws): self.ws, self.all = ws, bytearray()

    def until(self, end, limit):
        data, stop = bytearray(), time.monotonic() + limit
        while not data.endswith(end):
            left = stop - time.monotonic()
            require(left > 0, "terminal timed out")
            m = self.ws.recv(timeout=left)
            if isinstance(m, bytes): data += m; self.all += m
        return bytes(data)

    def run(self, code, limit):
        for i in range(0, len(code), 256): self.ws.send(code[i:i + 256]); time.sleep(0.02)
        self.ws.send(b"\x04")
        d = self.until(b"\x04>", limit)
        out, err = d[:-2].split(b"\x04", 1)
        require(out.startswith(b"OK"), "source not accepted")
        return out[2:], err


def session(board, sources, out, limit):
    from websockets.sync.client import connect
    address = f"{SITE.replace('https', 'wss')}/ws/board/{board}/serial"
    with connect(address, origin=SITE, open_timeout=20, close_timeout=3, user_agent_header=AGENT) as ws:
        t = Terminal(ws)
        ws.send(b"\r"); t.until(b">>> ", 10)
        ws.send(b"\x01"); t.until(b"CTRL-B to exit\r\n>", 8)
        text = b""
        try:
            for code in sources:
                o, e = t.run(code, limit); text += o
                if e: return text, e
        except BaseException:
            ws.send(b"\x03\x03"); time.sleep(1)          # the payload's own clean-up then runs
            raise
        finally:
            ws.send(b"\x02"); time.sleep(0.2)
            (out / "terminal.bin.gz").write_bytes(gzip.compress(bytes(t.all), mtime=0))
        return text, b""


def hand_back(site, name):
    """Leave the board as it was found. Never touches a design that somebody else started."""
    if site.designs()["enabled"] == name:
        for _ in range(10):
            if site.status()["clients"] == 0: break
            time.sleep(1)
        site.enable(HAND_BACK)
    stop = time.monotonic() + 180
    while time.monotonic() < stop:
        s = site.status()
        if s["clients"] or s["idle_display"]["state"] == "loaded": break
        time.sleep(8)
    return dict(enabled=site.designs()["enabled"], idle_display=s["idle_display"]["state"], clients=s["clients"], at=now())


def bench(a, out, receipt, plan):
    images = json.loads((a.images / "images.json").read_text())
    image = (a.images / images[a.image]["file"]).read_bytes(); sha = hashlib.sha256(image).hexdigest()
    require(sha == images[a.image]["sha256"], "image changed since it was built")
    name = "tt_um_frame_bench_" + sha[:8]
    suite = plan.make(a.suite); sources = parts(suite)
    require(b"khangelani" not in b"".join(sources + [image]), "name left in the payload")
    receipt.update(image=dict(name=name, **{k: v for k, v in images[a.image].items() if k != "sources"}),
                   payload_sha256=[hashlib.sha256(s).hexdigest() for s in sources], payload_bytes=[len(s) for s in sources])
    site = Site(a.board); status, gallery = site.status(), site.designs()
    uploads = [d["name"] for d in gallery["designs"] if d["source"] == "upload"]
    identity = status["board"].get("usb_serial"); require(identity, "board without identity")
    receipt.update(board_identity_sha256=hashlib.sha256(identity.encode()).hexdigest(), before=dict(
        clients=status["clients"], enabled=gallery["enabled"], uploads=len(uploads), version=status["version"]))
    require(status["reachable"] and status["board"]["present"] and status["kind"] == "fpga", "board offline")
    require(status["clients"] == 0 and gallery["enabled"] == IDLE, "board in use")
    require(len(uploads) < 15 or name in uploads, "an upload could evict another visitor's")
    error = b""
    try:
        if name not in uploads:
            r = site.upload(name, image); receipt["upload"] = r
            require(r.get("name") == name and r.get("size") == len(image) and not r.get("evicted"), "unexpected upload receipt")
        site.enable(name); require(site.designs()["enabled"] == name, "design not selected")
        receipt["payload_started"] = now()
        text, error = session(a.board, sources, out, a.limit)
        receipt["payload_ended"] = now()
    finally:
        receipt["after"] = hand_back(site, name)
    text = text.replace(b"\r\n", b"\n")
    (out / "terminal.log.gz").write_bytes(gzip.compress(text + error, mtime=0))
    if error: receipt["board_error"] = error.decode(errors="replace")[-1500:]
    result = check.judge(text.decode(errors="replace"), suite)
    if error: result["status"] = "FAIL"; result["failures"].append(dict(test="run", problems=["exception on the board"]))
    return result


def main(plan=plan, images="build/frame_board"):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--board", required=True); p.add_argument("--suite", choices=plan.SUITES, default="full")
    p.add_argument("--image", default="shared"); p.add_argument("--images", type=Path, default=ROOT / images)
    p.add_argument("--limit", type=float, default=150); p.add_argument("--out", type=Path, required=True)
    a = p.parse_args(); require(re.fullmatch(r"fpga-[1-9]", a.board), "expected fpga-1...fpga-4")
    a.out.mkdir(parents=True, exist_ok=False)
    receipt = dict(status="INCOMPLETE", board=a.board, suite=a.suite, started=now(),
                   commit=subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip())
    result = None
    try:
        result = bench(a, a.out, receipt, plan); receipt["status"] = result["status"]
    except Exception as e:
        receipt.update(status="FAILED", error=repr(e)); raise
    finally:
        receipt["ended"] = now()
        if result: receipt["result"] = result
        (a.out / "result.json").write_text(json.dumps(receipt, indent=1) + "\n")
        print(check.summary(result) if result else receipt["status"], receipt.get("board_error", ""))
    sys.exit(receipt["status"] != "PASS")


if __name__ == "__main__":
    main()
