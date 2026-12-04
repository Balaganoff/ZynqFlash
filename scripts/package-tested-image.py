#!/usr/bin/env python3
"""Repackage the exact user-tested SD image from ZIP into a verified .img.gz."""
import argparse
import gzip
import hashlib
from pathlib import Path
import zipfile

IMAGE_SHA256 = "3ec323b1fd008591f0b961733149ad0bf93592403ea85f3bc368f133178f1b26"
IMAGE_SIZE = 2049 * 1024**2


def package(archive, output):
    output = Path(output)
    if not output.name.endswith(".img.gz"):
        raise ValueError("Output must end in .img.gz")
    partial = output.with_name(output.name + ".partial")
    if output.exists() or partial.exists():
        raise FileExistsError("Output already exists")
    output.parent.mkdir(parents=True, exist_ok=True)
    try:
        with zipfile.ZipFile(archive) as source:
            candidates = [i for i in source.infolist()
                          if not i.is_dir() and i.filename.lower().endswith(".img")]
            if len(candidates) != 1 or candidates[0].file_size != IMAGE_SIZE:
                raise ValueError("ZIP must contain the single expected raw SD image")
            digest = hashlib.sha256()
            length = 0
            with source.open(candidates[0]) as image, partial.open("xb") as target:
                with gzip.GzipFile(fileobj=target, mode="wb", filename="", mtime=0,
                                   compresslevel=1) as compressed:
                    while chunk := image.read(4 * 1024**2):
                        length += len(chunk)
                        if length > IMAGE_SIZE:
                            raise ValueError("Image exceeds expected size")
                        digest.update(chunk)
                        compressed.write(chunk)
            if length != IMAGE_SIZE or digest.hexdigest() != IMAGE_SHA256:
                raise ValueError("Raw image differs from the exact user-tested build")
        digest = hashlib.sha256()
        length = 0
        with gzip.open(partial, "rb") as compressed:
            while chunk := compressed.read(4 * 1024**2):
                digest.update(chunk)
                length += len(chunk)
        if length != IMAGE_SIZE or digest.hexdigest() != IMAGE_SHA256:
            raise ValueError("gzip roundtrip verification failed")
        with partial.open("rb") as stream:
            digest = hashlib.sha256()
            while chunk := stream.read(4 * 1024**2):
                digest.update(chunk)
        partial.rename(output)
        (output.parent / "SHA256SUMS").write_text(
            f"{digest.hexdigest()}  {output.name}\n", encoding="ascii")
        print(f"Verified raw image SHA-256: {IMAGE_SHA256}")
        print(f"Published archive SHA-256: {digest.hexdigest()}")
        return digest.hexdigest()
    finally:
        partial.unlink(missing_ok=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    package(args.archive, args.output)
