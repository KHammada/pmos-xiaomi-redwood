#!/usr/bin/env python3
"""Print device-tree nodes matching a regex from a flattened DTB.

usage: dump-dtb.py live.dtb 'cci|camera|csiphy'
Phandle cells are left raw; the node that owns each phandle is listed at the end.
"""
import re
import struct
import sys


def parse(blob):
    off_struct, off_strings = struct.unpack_from(">II", blob, 8)
    pos, path, nodes = off_struct, [], {}
    while True:
        (tok,) = struct.unpack_from(">I", blob, pos)
        pos += 4
        if tok == 1:  # BEGIN_NODE
            end = blob.index(b"\0", pos)
            path.append(blob[pos:end].decode())
            nodes["/".join(path) or "/"] = {}
            pos = (end + 4) & ~3
        elif tok == 2:  # END_NODE
            path.pop()
        elif tok == 3:  # PROP
            size, name_off = struct.unpack_from(">II", blob, pos)
            pos += 8
            name = blob[off_strings + name_off : blob.index(b"\0", off_strings + name_off)]
            nodes["/".join(path) or "/"][name.decode()] = blob[pos : pos + size]
            pos = (pos + size + 3) & ~3
        elif tok == 9:  # END
            return nodes


def fmt(v):
    if not v:
        return "true"
    if v[-1] == 0 and all(32 <= c < 127 or c == 0 for c in v) and v[0]:
        return " | ".join(s.decode() for s in v[:-1].split(b"\0"))
    if len(v) % 4 == 0:
        return " ".join(hex(c) for c in struct.unpack(f">{len(v) // 4}I", v))
    return v.hex()


nodes = parse(open(sys.argv[1], "rb").read())
want = re.compile(sys.argv[2])
phandles = {struct.unpack(">I", p["phandle"])[0]: n for n, p in nodes.items() if "phandle" in p}
for path, props in nodes.items():
    if want.search(path):
        print(path)
        for k, v in props.items():
            print(f"    {k} = {fmt(v)}")
print("# phandles")
for h, n in sorted(phandles.items()):
    print(f"# {h:#x} {n}")
