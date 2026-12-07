"""Join the public release parts and verify the SQLite file before opening it."""
import argparse
import hashlib
import lzma
from pathlib import Path
from tempfile import NamedTemporaryFile


def unpack(parts_dir, destination):
    parts = sorted(parts_dir.glob("atlas-public.xz.part-*"))
    if [part.name for part in parts] != [f"atlas-public.xz.part-{index:02}" for index in range(len(parts))] or not parts:
        raise ValueError("Public database parts are missing or out of sequence")
    expected = (parts_dir / "atlas-public.sha256").read_text().strip()
    if destination.exists():
        raise FileExistsError(destination)
    payload = lzma.decompress(b"".join(part.read_bytes() for part in parts))
    if hashlib.sha256(payload).hexdigest() != expected or not payload.startswith(b"SQLite format 3\x00"):
        raise ValueError("Public data failed integrity verification")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=destination.parent, delete=False) as tmp:
        tmp.write(payload)
    try:
        Path(tmp.name).chmod(0o644)
        Path(tmp.name).rename(destination)
    finally:
        Path(tmp.name).unlink(missing_ok=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--parts-dir", type=Path, default=Path("data"))
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    unpack(args.parts_dir, args.out)
