#!/usr/bin/env python3
"""Dump a CamX com.qti.sensormodule.*.bin ("QTI Chromatix Header") as a symbol list.

usage: dump-sensormodule.py FILE.bin
Layout, inferred from the redwood files: a section table at 0xa8, then 56-byte symbol
entries {id, name[32], 3 x u32, data offset, size} pointing into a data section.
"""
import struct
import sys


def symbols(blob):
    sym_off, sym_size, _, data_off = struct.unpack_from("<4I", blob, 0xAC)
    for pos in range(sym_off, sym_off + sym_size, 56):
        ident, name, *_, off, size = struct.unpack_from("<I32s5I", blob, pos)
        yield ident, name.split(b"\0")[0].decode(), blob[data_off + off : data_off + off + size]


if __name__ == "__main__":
    for ident, name, data in symbols(open(sys.argv[1], "rb").read()):
        text = data.rstrip(b"\0")
        if len(data) > 4 and len(text) > 2 and all(32 <= c < 127 for c in text):
            value = text.decode()
        elif data and len(data) % 4 == 0 and len(data) <= 64:
            value = " ".join(f"{v:#x}" for (v,) in struct.iter_unpack("<I", data))
        else:
            value = data[:48].hex() + (f"... ({len(data)} B)" if len(data) > 48 else "")
        print(ident, name, value)
