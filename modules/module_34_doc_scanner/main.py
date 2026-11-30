"""PNG header metadata inspection only; no OCR or upload."""
import argparse
import json
import struct
import zlib
from pathlib import Path

def inspect_png(data):
    if not isinstance(data, bytes) or not 33 <= len(data) <= 2_000_000:
        raise ValueError("invalid image size")
    if data[:8] != b"\x89PNG\r\n\x1a\n" or data[8:16] != b"\x00\x00\x00\x0dIHDR":
        raise ValueError("PNG IHDR required")
    if zlib.crc32(data[12:29]) != struct.unpack(">I",data[29:33])[0]:
        raise ValueError("invalid header CRC")
    width,height = struct.unpack(">II", data[16:24])
    if not 1 <= width <= 10000 or not 1 <= height <= 10000:
        raise ValueError("invalid dimensions")
    return {"format":"PNG","width":width,"height":height,"header_only":True,"ocr":False,"uploaded":False}

def main():
    p = argparse.ArgumentParser()
    p.add_argument("image", type=Path)
    a = p.parse_args()
    if a.image.is_symlink() or not a.image.is_file() or a.image.stat().st_size > 2_000_000:
        p.error("invalid local image")
    with a.image.open("rb") as f:
        data = f.read(2_000_001)
    print(json.dumps(inspect_png(data)))

if __name__ == "__main__":
    main()
