"""A keeper (instant.keeper) for the comparisons, whose networks remember: the SDK's networks give the same for the same input, and running them is most
of the time of those tests. An answer is kept under the hash of the input, the network and the SDK's files, so anything else asks the real network, which is
opened only then. kept_networks.py SOCKET FOLDER; ends with its standard input."""
import hashlib, os, sys
from pathlib import Path
from instant import keeper, sdknet

MOST = 2 << 30                         # bytes in FOLDER; beyond that nothing more is kept


class Kept:
    folder = None

    def __init__(self, sdk, model, size=(0, 0), iso=0):
        self.key, self.sizes, self.real, self.process = (sdk, model, size, iso), sdknet.sizes(model, size), None, self
        files = [os.stat(Path(sdk) / f) for f in (sdknet.LIBRARY, "bin/models/" + model)]
        self.name = repr([model, list(size), iso, *((s.st_size, s.st_mtime_ns) for s in files)]).encode()

    def poll(self): return self.real.process.poll() if self.real else None

    def run(self, data):
        file = self.folder / hashlib.sha256(self.name + b"\0" + data).hexdigest()
        if file.exists() and len(answer := file.read_bytes()) == self.sizes[1]: return answer
        self.real = self.real or sdknet.Network(*self.key); answer = self.real.run(data)
        if sum(f.stat().st_size for f in self.folder.iterdir()) + len(answer) < MOST:
            new = self.folder / f"new-{os.getpid()}-{id(self)}"; new.write_bytes(answer); new.replace(file)
        return answer

    def close(self):
        if self.real: self.real.close()


if __name__ == "__main__":
    Kept.folder = Path(sys.argv[2]); Kept.folder.mkdir(parents=True, exist_ok=True)
    k = keeper.Keeper(sys.argv[1], Kept); print("on", flush=True); sys.stdin.read(); k.close()
