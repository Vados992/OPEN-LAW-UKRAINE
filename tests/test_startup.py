import io
import hashlib

import pytest

from legal.bundles import assemble, PARTS
from legal.preflight import probe


def test_reassembly():
    for path, spec in PARTS.items():
        b = io.BytesIO()
        assemble(path, b)
        assert len(b.getbuffer()) == spec["bytes"]
        assert hashlib.sha256(b.getbuffer()).hexdigest() == spec["sha256"]


def test_reject_incomplete_download(tmp_path):
    path = next(iter(PARTS))
    target = tmp_path / (path + ".parts")
    target.mkdir(parents=True)
    with pytest.raises(FileNotFoundError):
        assemble(path, io.BytesIO(), tmp_path)
    (target / "000.part").write_bytes(b"wrong")
    with pytest.raises(ValueError, match="fragment"):
        assemble(path, io.BytesIO(), tmp_path)


def test_missing_worker():
    with pytest.raises(RuntimeError, match="not ready"):
        probe(lambda _: dict(database=1, indexed=True, ready=True, worker=False))
