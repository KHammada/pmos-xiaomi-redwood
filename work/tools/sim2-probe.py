#!/usr/bin/env python3
"""Stage 0 of dual SIM: do SMS and call indications for SIM 2 reach a QMI
client bound to the secondary subscription? Runs on the phone as root, next to
ModemManager. Prints message ids and TLV sizes only, never numbers or text.

While it runs, SMS for SIM 2 reach it alone and are neither stored nor
acknowledged: use test messages only.

    python3 sim2-probe.py [seconds]
"""
import select
import socket
import struct
import sys
import time

CTRL_PORT = 0xFFFFFFFE
NEW_SERVER, NEW_LOOKUP = 4, 10
WMS, VOICE = 5, 9
BIND = {WMS: 0x004C, VOICE: 0x0044}  # vendor-header ids, not in libqmi
# event registration: WMS Set Event Report (new MT message), VOICE Indication
# Register (call notification events)
REGISTER = {WMS: (0x0001, 0x10), VOICE: (0x0003, 0x13)}


def lookup(service):
    s = socket.socket(socket.AF_QIPCRTR, socket.SOCK_DGRAM)
    s.settimeout(5)
    node = s.getsockname()[0]
    s.sendto(struct.pack("<5I", NEW_LOOKUP, service, 0, 0, 0), (node, CTRL_PORT))
    while True:
        cmd, found, _, snode, port = struct.unpack("<5I", s.recv(64)[:20])
        if cmd == NEW_SERVER and found == service:
            return snode, port
        if cmd == NEW_SERVER and not found:
            raise SystemExit(f"service {service} not found")


def tlvs(data):
    out, i = {}, 0
    while i + 3 <= len(data):
        kind, size = struct.unpack_from("<BH", data, i)
        out[kind] = data[i + 3 : i + 3 + size]
        i += 3 + size
    return out


def parse(packet):
    flags, _, msg, size = struct.unpack_from("<BHHH", packet)
    return flags, msg, tlvs(packet[7 : 7 + size])


def request(sock, addr, txn, msg, kind, value):
    body = struct.pack("<BHB", kind, 1, value)
    sock.sendto(struct.pack("<BHHH", 0, txn, msg, len(body)) + body, addr)
    sock.settimeout(5)
    while True:
        flags, got, fields = parse(sock.recv(4096))
        if flags == 2 and got == msg:
            result, error = struct.unpack("<HH", fields[2])
            return "ok" if not result else f"error {error}"


def main():
    seconds = int(sys.argv[1]) if len(sys.argv) > 1 else 600
    names = {}
    for service, label in ((WMS, "wms"), (VOICE, "voice")):
        addr = lookup(service)
        for sub in (0, 1):
            sock = socket.socket(socket.AF_QIPCRTR, socket.SOCK_DGRAM)
            name = f"{label} sim{sub + 1}"
            bound = request(sock, addr, 1, BIND[service], 0x01, sub)
            msg, kind = REGISTER[service]
            print(f"{name}: bind {bound}, register {request(sock, addr, 2, msg, kind, 1)}", flush=True)
            sock.settimeout(None)
            names[sock] = name

    end = time.time() + seconds
    while time.time() < end:
        for sock in select.select(list(names), [], [], 5)[0]:
            flags, msg, fields = parse(sock.recv(4096))
            if flags == 4:
                sizes = " ".join(f"{k:#04x}[{len(v)}]" for k, v in fields.items())
                print(f"{time.strftime('%T')} {names[sock]}: indication {msg:#06x} {sizes}", flush=True)


if __name__ == "__main__":
    main()
