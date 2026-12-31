"""Verify the bundled offline data, streaming the large archives in numeric order."""

import hashlib
import io
import json
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
PARTS = json.loads((ROOT / "seed/parts.json").read_text(encoding="utf-8"))


def assemble(name, stream, root=ROOT):
    spec = PARTS[name]
    folder = root / (name + ".parts")
    full = hashlib.sha256()
    size = 0
    for i, expected in enumerate(spec["parts"]):
        part = folder / f"{i:03}.part"
        data = part.read_bytes()
        if hashlib.sha256(data).hexdigest() != expected:
            raise ValueError(f"Corrupt data fragment {part.name} of {name}")
        full.update(data)
        size += len(data)
        stream.write(data)
    if full.hexdigest() != spec["sha256"] or size != spec["bytes"]:
        raise ValueError(f"Archive integrity check failed for {name}")


def snapshot_bytes(path):
    name = path.relative_to(ROOT).as_posix()
    if name not in PARTS:
        return path.read_bytes()
    with io.BytesIO() as data:
        assemble(name, data)
        return data.getvalue()


@contextmanager
def primary_corpus():
    # Keep packaged inputs read-only. Files exist only for the duration of import.
    with TemporaryDirectory(prefix="olu-") as temp:
        dest = Path(temp)
        for line in (
            (ROOT / "seed/Corpus.sha256").read_text(encoding="utf-8").splitlines()
        ):
            expected, name = line.split()
            target = dest / Path(name).name
            if name in PARTS:
                with target.open("wb") as stream:
                    assemble(name, stream)
            else:
                target.write_bytes((ROOT / name).read_bytes())
            with target.open("rb") as stream:
                if hashlib.file_digest(stream, "sha256").hexdigest() != expected:
                    raise ValueError(f"Incorrect source digest for {name}")
        yield dest


def verify():
    from .register import archived, CONFIG

    for key in CONFIG:
        archived(key)
    with primary_corpus() as folder:
        assert (folder / "laws.zip").is_file()
    print(f"Verified {len(CONFIG)} reference responses and the primary corpus")


if __name__ == "__main__":
    verify()
