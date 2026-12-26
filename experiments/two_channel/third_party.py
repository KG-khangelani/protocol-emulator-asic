"""Judges that share nothing with this project: pinned downloads, and sigrok's protocol decoders.

`fetch` downloads a pinned version into build/third_party/ and checks its SHA-256.
Nothing that it downloads is copied into this repository.

`decode` runs decoders of libsigrokdecode over recorded pins:

    r = decode("usb_signalling+usb_packet", 60e6, {"dp": levels, "dm": levels}, {"signalling": "low-speed"})
    r.texts("usb_packet", "packet-setup")      # longest text of each annotation of one class
    r.python["usb_packet"]                     # (first sample, last sample, data) for the next decoder

A channel is one level per sample: bytes, or any list of 0 and 1. Independent: the
decoders themselves. Ours is only `Decoder`, which stands in for sigrok's C library.
"""
import gzip
import hashlib
import importlib.util
import io
import shutil
import sys
import tarfile
import tempfile
import types
import urllib.request
import zipfile
from collections import namedtuple
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
STORE = ROOT / "build/third_party"
GITHUB = "https://codeload.github.com/{}/tar.gz/{}"
SOURCES = {     # name: (address, SHA-256). For a .tar.gz it is the hash of the plain tar inside.
    "sigrok": (GITHUB.format("sigrokproject/libsigrokdecode", "71f451443029322d57376214c330b518efd84f88"),
               "502fac603b3da3c853ef4b67042168fc469a242e3394619e31763dd0797daf33"),
    "can": (GITHUB.format("freecores/can", "470f0e7ab174dfef01a05f5d5ad01f28f6f4dc17"),
            "5b065b381a62251bdefe616d47c916c42c5dab2b5acffa5e9d1a860ff97839a4"),
    "usb_hid_host": (GITHUB.format("nand2mario/usb_hid_host", "746c9aa58e8b0990bd207361a25322c6dc5fc148"),
                     "9e196cd0c4d60e84b3e43dbb62391ca75a7dd877faa729a7788c12e795365703"),
}


def fetch(name, url=None, sha256=None):
    """The unpacked folder of an archive, or the path of a single file. Raises OSError without a network."""
    if url is None: url, sha256 = SOURCES[name]
    done = STORE / f"{name}-{sha256[:12]}"
    if done.exists(): return done
    with urllib.request.urlopen(url, timeout=120) as r: data = r.read()
    packed = "/tar.gz/" in url or url.endswith((".tar.gz", ".tgz"))
    if packed:                       # the packing may change on the server, the content may not
        data = gzip.decompress(data)
    got = hashlib.sha256(data).hexdigest()
    if got != sha256: raise ValueError(f"{name}: SHA-256 is {got}, expected {sha256}")
    STORE.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(dir=STORE))
    try:
        if packed:
            with tarfile.open(fileobj=io.BytesIO(data)) as t: t.extractall(work / "x", filter="data")
        elif url.endswith((".zip", ".whl")):
            with zipfile.ZipFile(io.BytesIO(data)) as z: z.extractall(work / "x")
        else:
            (work / "x").write_bytes(data)
        out, inside = work / "x", None
        if out.is_dir(): inside = list(out.iterdir())
        if inside and len(inside) == 1 and inside[0].is_dir(): out = inside[0]
        try: out.rename(done)
        except OSError:
            if not done.exists(): raise            # otherwise another caller finished first
    finally: shutil.rmtree(work)
    return done


# ------------------------------------------------- the part of sigrok's C library that decoders use
ANN, PYTHON, BINARY, LOGIC, META = range(5)
Note = namedtuple("Note", "ss es decoder cls texts")


class Pins:
    """Levels of all channels as edge lists. A channel that is not connected reads 255, as in sigrok."""
    def __init__(self, channels, names):
        unknown = set(channels) - set(names)
        assert not unknown, f"no channel {unknown}, there are {names}"
        self.size = min(map(len, channels.values()))
        self.levels, self.edges = [], []
        for n in names:
            raw = bytes(channels[n]) if n in channels else None
            self.levels.append(raw)
            edges, at = [], 0
            while raw is not None:
                at = raw.find(1 - raw[at], at)
                if at < 0: break
                edges.append(at)
            self.edges.append(edges)
        self.near = [0] * len(names)           # per channel: first edge that may still matter

    def at(self, n): return tuple(255 if raw is None else raw[n] for raw in self.levels)

    def next_edge(self, ch, n):
        """First edge at or after sample n."""
        e, i = self.edges[ch], self.near[ch]
        while i and e[i - 1] >= n: i -= 1
        while i < len(e) and e[i] < n: i += 1
        self.near[ch] = i
        return e[i] if i < len(e) else self.size

    def find(self, cond, now):
        """First sample, from `now` on, where all terms hold. An edge at `now` was already seen."""
        n = now
        while n < self.size:
            start = n
            for key, want in cond.items():
                if key == "skip":
                    if want < 0: return self.size
                    n = max(n, now + want); continue
                if self.levels[key] is None: return self.size
                if want in "lh":
                    if self.levels[key][n] != (want == "h"): n = self.next_edge(key, n)
                elif want == "n":              # no edge
                    if n > now and self.next_edge(key, n) == n: n += 1
                else:
                    n = self.next_edge(key, max(n, now + 1))
                    if n < self.size and want in "rf" and self.levels[key][n] != (want == "r"): n += 1
                if n >= self.size: return self.size
            if n == start: return n
        return self.size


class Decoder:
    """Base class of every decoder. Rules as in type_decoder.c and instance.c of libsigrokdecode."""
    def register(self, output, proto_id=None, meta=None):
        self.__dict__.setdefault("_outputs", []).append(output)
        return len(self._outputs) - 1

    def has_channel(self, index): return self._pins.levels[index] is not None

    def put(self, ss, es, out, data):
        kind, r, me = self._outputs[out], self._result, type(self).id
        if kind == ANN: r.notes.append(Note(ss, es, me, self.annotations[data[0]][0], data[1]))
        elif kind == BINARY: r.binary[me].append((ss, es, data[0], bytes(data[1])))
        elif kind == PYTHON:
            r.python[me].append((ss, es, data))
            if self._next: self._next.decode(ss, es, data)

    def wait(self, conds=None):
        if not conds: conds = [{"skip": 1 if self.samplenum or self._waited else 0}]
        elif isinstance(conds, dict): conds = [conds]
        self._waited = True
        hits = [self._pins.find(c, self.samplenum) for c in conds]
        n = min(hits)
        if n >= self._pins.size:
            self.samplenum = self._pins.size
            raise EOFError("samples exhausted")
        self.samplenum, self.matched = n, tuple(h == n for h in hits)
        return self._pins.at(n)


class Result:
    """notes: every annotation in the order it was made. python, binary: other outputs of each decoder."""
    def __init__(self, names):
        self.notes = []
        self.python, self.binary = {n: [] for n in names}, {n: [] for n in names}

    def texts(self, decoder, *classes):
        return [n.texts[0] for n in self.notes if n.decoder == decoder and (not classes or n.cls in classes)]

    def warnings(self):
        """Everything that any decoder complains about."""
        return [n for n in self.notes if any(w in n.cls for w in ("warn", "err", "invalid"))]


def load(name):
    """The Decoder class of one sigrok decoder. They import `sigrokdecode` and `common` by plain name."""
    full = f"sigrok_decoders.{name}"
    if full not in sys.modules:
        srd = types.ModuleType("sigrokdecode")
        srd.Decoder, srd.SRD_CONF_SAMPLERATE = Decoder, 10000
        srd.OUTPUT_ANN, srd.OUTPUT_PYTHON, srd.OUTPUT_BINARY, srd.OUTPUT_LOGIC, srd.OUTPUT_META = range(5)
        folder = fetch("sigrok") / "decoders"
        spec = importlib.util.spec_from_file_location(full, folder / name / "__init__.py",
                                                      submodule_search_locations=[str(folder / name)])
        sys.modules.setdefault("sigrokdecode", srd)
        sys.modules[full] = module = importlib.util.module_from_spec(spec)
        sys.path.insert(0, str(folder))
        try: spec.loader.exec_module(module)
        except BaseException: del sys.modules[full]; raise
        finally: sys.path.remove(str(folder))
    return sys.modules[full].Decoder


def decode(name, samplerate, channels, options=None):
    """Run `name`, or a stack "first+second+...", over all samples. An option goes to each decoder that has it."""
    names = name.split("+")
    kinds, options = [load(n) for n in names], dict(options or {})
    must, may = (getattr(kinds[0], k, ()) for k in ("channels", "optional_channels"))
    for below, above in zip(kinds, kinds[1:]):
        assert set(below.outputs) & set(above.inputs), f"{above.id} does not follow {below.id}"
    result, stack, used = Result([k.id for k in kinds]), [], set()
    pins = Pins(channels, [c["id"] for c in (*must, *may)])
    missing = {c["id"] for c in must} - set(channels)
    assert not missing, f"{names[0]} needs {missing}"
    for kind in kinds:
        d = kind()
        d.options = {}
        for o in getattr(kind, "options", ()):
            d.options[o["id"]] = v = options.get(o["id"], o["default"])
            assert v in o.get("values", (v,)), f"{o['id']} must be one of {o['values']}"
            used.add(o["id"])
        d._result, d._pins, d._next, d._waited = result, pins, None, False
        d.samplenum, d.matched = 0, None
        if stack: stack[-1]._next = d
        stack.append(d)
    assert set(options) <= used, f"no option {set(options) - used}, there are {used}"
    for d in stack:
        if hasattr(d, "metadata"): d.metadata(10000, int(samplerate))
        d.start()
    try: stack[0].decode()
    except EOFError: pass
    return result
