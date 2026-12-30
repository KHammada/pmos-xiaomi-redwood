#!/usr/bin/env python3
"""Summarize a redwood sensormodule.bin: identity, power-up order, modes, register tables.

usage: summarize-sensor.py FILE.bin            identity, power sequence, mode table
       summarize-sensor.py FILE.bin init       init registers ("addr value delay_us")
       summarize-sensor.py FILE.bin mode N     registers of mode N
Field offsets are inferred; sensor IDs match the Android kernel log (ov16a1q) and
the public OV02B10 chip ID. Vendor register tables: do not commit the output.
"""
import importlib
import struct
import sys

sys.dont_write_bytecode = True
symbols = importlib.import_module("dump-sensormodule").symbols
POWER = {0: "MCLK", 1: "VANA", 2: "VDIG", 3: "VIO", 4: "VAF", 8: "RESET"}


def u32(d):
    return struct.unpack(f"<{len(d) // 4}I", d[: len(d) // 4 * 4])


def registers(syms, ident):
    d = u32(syms[ident][1])
    for i in range(0, len(d), 10):
        rec = d[i : i + 10]
        value = int.from_bytes(syms[rec[4]][1], "little")
        delay = int.from_bytes(syms[rec[9]][1], "little")
        yield rec[2], value, delay


def load(path):
    syms = {i: (n, d) for i, n, d in symbols(open(path, "rb").read())}
    first = {}
    for i, (n, d) in syms.items():
        first.setdefault(n, (i, d))
    modes, init = [], []
    table = first["resolutionData"][1]
    for off in range(0, len(table), 196):
        r = u32(table[off : off + 196])
        stream = u32(syms[r[2]][1])
        modes.append(dict(w=stream[4], h=stream[5], bits=stream[6], llp=r[3], fll=r[4], opclk=r[7],
                          fps=struct.unpack_from("<d", table, off + 40)[0], count=r[23], regs=r[24]))
    in_init = False
    for i, (n, d) in syms.items():
        if n == "initSettings":
            in_init = True
        elif in_init and n == "regSetting" and d and len(d) % 40 == 0:
            init.append(i)
            in_init = False
    return syms, first, modes, init


if __name__ == "__main__":
    syms, first, modes, init = load(sys.argv[1])
    if sys.argv[2:3] == ["init"]:
        for i in init:
            for a, v, t in registers(syms, i):
                print(f"{a:#06x} {v:#06x} {t}")
    elif sys.argv[2:3] == ["mode"]:
        for a, v, t in registers(syms, modes[int(sys.argv[3])]["regs"]):
            print(f"{a:#06x} {v:#06x} {t}")
    else:
        drv = u32(first["sensorDriverData"][1])
        print(f"i2c 7-bit {drv[7] >> 1:#04x}, id reg {drv[10]:#06x} = {drv[11]:#06x}")
        print(f"laneAssign {first['laneAssign'][1][::-1].hex()}")
        p = u32(first["powerSetting"][1])
        print("power up:", ", ".join(f"{POWER.get(t, t)}={v} +{ms}ms" for t, v, ms in zip(p[::3], p[1::3], p[2::3])))
        print("init registers:", sum(len(list(registers(syms, i))) for i in init))
        for n, m in enumerate(modes):
            print(f"mode {n}: {m['w']}x{m['h']} RAW{m['bits']} {m['fps']:.2f}fps llp={m['llp']} "
                  f"fll={m['fll']} opclk={m['opclk'] / 1e6:g}MHz regs={m['count']}")
