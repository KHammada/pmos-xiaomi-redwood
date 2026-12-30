#!/usr/bin/env python3
"""Record the Goodix HAL's TA messages and sensor ioctls on Android (rooted, frida-server).

Usage: fp-trace.py OUT_DIR PID. The output holds biometric data: keep it out of the repo.
"""
import os
import sys
import time

import frida

HOOKS = r"""
const g = Process.getModuleByName('libgf_ca.so').getExportByName('gf_ca_invoke_command');
let seq = 0;
Interceptor.attach(g, {
  onEnter(a) {
    this.n = seq++; this.cmd = a[1].toInt32(); this.buf = a[2]; this.len = a[3].toUInt32();
    send({t: 'cmd', n: this.n, dir: 'in', cmd: this.cmd, len: this.len}, this.buf.readByteArray(this.len));
  },
  onLeave(r) {
    send({t: 'cmd', n: this.n, dir: 'out', cmd: this.cmd, len: this.len, ret: r.toInt32()},
         this.buf.readByteArray(this.len));
  }
});
Interceptor.attach(Process.getModuleByName('libc.so').getExportByName('ioctl'), {
  onEnter(a) {
    const req = a[1].toUInt32();
    if (((req >>> 8) & 0xff) === 0x67) send({t: 'ioctl', n: seq, nr: req & 0xff});
  }
});
"""


def main():
    out, pid = sys.argv[1], int(sys.argv[2])
    os.makedirs(out, mode=0o700, exist_ok=True)
    log = open(os.path.join(out, "calls.log"), "a", buffering=1)

    def note(line):
        line = f"{time.strftime('%T')} {line}"
        print(line, flush=True)
        log.write(line + "\n")

    def on_message(message, data):
        if message["type"] != "send":
            note(f"script error: {message.get('description')}")
            return
        p = message["payload"]
        if p["t"] == "ioctl":
            note(f"ioctl nr={p['nr']} (before call {p['n']})")
            return
        with open(os.path.join(out, f"{p['n']:05d}-{p['cmd']}-{p['dir']}.bin"), "wb") as f:
            f.write(data or b"")
        if p["dir"] == "out":
            note(f"call {p['n']} cmd={p['cmd']} len={p['len']} ret={p['ret']}")

    session = frida.get_usb_device().attach(pid)
    session.on("detached", lambda *a: note(f"detached: {a[0]}"))
    script = session.create_script(HOOKS)
    script.on("message", on_message)
    script.load()
    note("hooked")
    time.sleep(1800)
    session.detach()


if __name__ == "__main__":
    main()
