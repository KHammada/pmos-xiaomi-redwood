#!/usr/bin/env python3
"""Record QRTR (QMI) traffic of Android processes (rooted, frida-server).

Usage: qmi-trace.py OUT_FILE SECONDS PID... . The output may hold location and
subscriber data: keep it out of the repo.
Line: time pid direction fd node:port hex.
"""
import sys
import time

import frida

HOOKS = r"""
const libc = Process.getModuleByName('libc.so');
const f = n => libc.getExportByName(n);
const sockopt = new NativeFunction(f('getsockopt'), 'int', ['int', 'int', 'int', 'pointer', 'pointer']);
const peername = new NativeFunction(f('getpeername'), 'int', ['int', 'pointer', 'pointer']);
function isQrtr(fd) {
  const v = Memory.alloc(4), l = Memory.alloc(4);
  l.writeU32(4);
  return sockopt(fd, 1, 39 /* SO_DOMAIN */, v, l) === 0 && v.readU32() === 42;
}
function addr(sa, fd) {
  if (sa.isNull()) {
    sa = Memory.alloc(12);
    const l = Memory.alloc(4);
    l.writeU32(12);
    if (peername(fd, sa, l) !== 0) return '?';
  }
  return sa.add(4).readU32() + ':' + sa.add(8).readU32();
}
function emit(dir, fd, buf, len, sa) {
  if (len > 0 && isQrtr(fd))
    send({dir, fd, peer: addr(sa, fd)}, buf.readByteArray(Math.min(len, 4096)));
}
const NONE = ptr(0);
for (const [name, dir, hasAddr] of [['sendto', 'tx', true], ['send', 'tx', false], ['write', 'tx', false]])
  Interceptor.attach(f(name), {
    onEnter(a) { emit(dir, a[0].toInt32(), a[1], a[2].toInt32(), hasAddr && name === 'sendto' ? a[4] : NONE); }
  });
for (const [name, hasAddr] of [['recvfrom', true], ['recv', false], ['read', false]])
  Interceptor.attach(f(name), {
    onEnter(a) { this.fd = a[0].toInt32(); this.buf = a[1]; this.sa = hasAddr ? a[4] : NONE; },
    onLeave(r) { emit('rx', this.fd, this.buf, r.toInt32(), this.sa); }
  });
for (const [name, dir] of [['sendmsg', 'tx'], ['recvmsg', 'rx']])
  Interceptor.attach(f(name), {
    onEnter(a) { this.fd = a[0].toInt32(); this.msg = a[1]; },
    onLeave(r) {
      const n = r.toInt32();
      if (n <= 0 || !isQrtr(this.fd)) return;
      const iov = this.msg.add(16).readPointer();
      emit(dir, this.fd, iov.readPointer(), Math.min(n, iov.add(8).readU64().toNumber()),
           this.msg.readPointer());
    }
  });
"""


def main():
    out, seconds, pids = sys.argv[1], int(sys.argv[2]), [int(p) for p in sys.argv[3:]]
    log = open(out, "a", buffering=1)
    device = frida.get_usb_device()
    sessions = []
    for pid in pids:
        def on_message(message, data, pid=pid):
            if message["type"] != "send":
                print(f"{pid} script error: {message.get('description')}", flush=True)
                return
            p = message["payload"]
            log.write(f"{time.time():.3f} {pid} {p['dir']} {p['fd']} {p['peer']} {(data or b'').hex()}\n")

        try:
            session = device.attach(pid)
            script = session.create_script(HOOKS)
            script.on("message", on_message)
            script.load()
            sessions.append(session)
            print(f"hooked {pid}", flush=True)
        except Exception as e:  # one hardened daemon must not stop the others
            print(f"{pid} failed: {e}", flush=True)
    print("ready", flush=True)
    time.sleep(seconds)
    for session in sessions:
        session.detach()


if __name__ == "__main__":
    main()
