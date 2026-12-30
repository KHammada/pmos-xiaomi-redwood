#!/usr/bin/env python3
"""Decode the CCI writes in a camera-trace.sh log.

camera-decode.py LOG [REG ...]   print "time sid register bytes" (hex), only REGs if given.
The output holds vendor register tables: keep it outside the repository.
"""
import re
import sys

LINE = re.compile(r"(\d+\.\d+): .*?(?:set param sid (0x\w+)|LOAD_DATA_ADDR (0x\w+|0), q:|addr type (\d) data type)")


def writes(lines):
    """Yield (time, sid, register, data). A command is 0x9 | len << 4, then len bytes, padded to 4."""
    sid, width, buf = None, 2, b""
    for line in lines:
        m = LINE.search(line)
        if not m:
            continue
        time, new_sid, word, addr_type = m.groups()
        if new_sid:
            sid, width, buf = int(new_sid, 16), 2, b""
            continue
        if addr_type:  # register address bytes, logged before the data words
            width = int(addr_type)
            continue
        buf += int(word, 16).to_bytes(4, "little")
        if buf[0] & 0xF != 9:  # not an I2C write (delay, report, ...)
            buf = b""
            continue
        n = buf[0] >> 4
        if len(buf) < 1 + n:
            continue
        yield time, sid, int.from_bytes(buf[1:1 + width], "big"), buf[1 + width:1 + n]
        buf = b""


if __name__ == "__main__":
    sample = [f"1.0: x set param sid 0x10", "1.0: x LOAD_DATA_ADDR 0x18400349, q:", "1.0: x LOAD_DATA_ADDR 0xc3, q:"]
    assert list(writes(sample)) == [("1.0", 0x10, 0x340, b"\x18\xc3")]
    sample = ["1.0: x set param sid 0x3c", "1.0: x addr type 1 data type 1", "1.0: x LOAD_DATA_ADDR 0x01fd29, q:"]
    assert list(writes(sample)) == [("1.0", 0x3C, 0xFD, b"\x01")]
    want = {int(r, 16) for r in sys.argv[2:]}
    with open(sys.argv[1], errors="replace") as f:
        for time, sid, reg, data in writes(f):
            if not want or reg in want:
                print(time, f"{sid:#04x}" if sid is not None else "?", f"{reg:#06x}", data.hex())
