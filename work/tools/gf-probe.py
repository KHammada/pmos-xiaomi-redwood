#!/usr/bin/env python3
"""Send read-only bring-up commands to the loaded `gfred` app (run as root on the phone).

Needs qsee-supplicant and qsee-app-loader running. No enroll, save or remove.
With `--touch`, then polls the interrupt command for 5 minutes and logs finger events.
"""
import ctypes, fcntl, mmap, os, struct, sys, time

QSEECOM_IMPL_ID = 5
VALUE_IN, MEMREF_IN, MEMREF_OUT, MEMREF_INOUT = 1, 5, 6, 7


def ioc(direction, nr, size):
    return direction << 30 | size << 16 | 0xA4 << 8 | nr


TEE_VERSION = ioc(2, 0, 12)
TEE_SHM_ALLOC = ioc(3, 1, 16)
TEE_OPEN_SESSION = ioc(2, 2, 16)
TEE_INVOKE = ioc(2, 3, 16)


def open_client():
    for i in range(8):
        try:
            fd = os.open(f"/dev/tee{i}", os.O_RDWR)
        except OSError:
            continue
        version = bytearray(12)
        fcntl.ioctl(fd, TEE_VERSION, version)
        if struct.unpack_from("<I", version)[0] == QSEECOM_IMPL_ID:
            return fd
        os.close(fd)
    raise SystemExit("no qseecom TEE device")


def shm(fd, size):
    data = bytearray(struct.pack("<QIi", size, 0, 0))
    mfd = fcntl.ioctl(fd, TEE_SHM_ALLOC, data, True)
    size, _, ident = struct.unpack("<QIi", data)
    buf = mmap.mmap(mfd, size)
    os.close(mfd)
    buf[:] = bytes(size)
    return ident, buf


def call(fd, request, header, params):
    arg = ctypes.create_string_buffer(header + b"".join(struct.pack("<4Q", *p) for p in params))
    fcntl.ioctl(fd, request, struct.pack("<QQ", ctypes.addressof(arg), len(arg) - 1))
    return arg.raw


def main():
    sensor = os.open("/dev/goodix_fp", os.O_RDWR)
    fcntl.ioctl(sensor, ord("g") << 8 | 7)  # GF_IOC_ENABLE_POWER, needed before the rest
    fcntl.ioctl(sensor, ord("g") << 8 | 2)  # GF_IOC_RESET
    fcntl.ioctl(sensor, ord("g") << 8 | 3)  # GF_IOC_ENABLE_IRQ
    time.sleep(0.1)

    fd = open_client()
    name_id, name = shm(fd, 64)
    name[:6] = b"gfred\0"
    out = call(fd, TEE_OPEN_SESSION, struct.pack("<32x6I", 0, 0, 0, 0, 0, 1),
               [(MEMREF_IN, 0, 6, name_id)])
    session, ret = struct.unpack_from("<II", out, 40)
    if ret:
        raise SystemExit(f"open session failed: {ret:#x}")

    msg_id, msg = shm(fd, 4096)
    token = 0

    def invoke(command, size, body_id):
        nonlocal token
        token += 1
        now = time.localtime()
        msg[:192] = bytes(192)
        struct.pack_into("<II", msg, 8, token, 1)  # token, class 1
        struct.pack_into("<Q", msg, 16, (now.tm_hour * 3600 + now.tm_min * 60 + now.tm_sec) * 1000)
        struct.pack_into("<II", msg, 32, command, size)
        # The app reads the body address from request offset 0, 4 bytes wide.
        out = call(fd, TEE_INVOKE, struct.pack("<6I", 0, session, 0, 0, 0, 4),
                   [(MEMREF_IN, 0, 128, msg_id), (MEMREF_OUT, 128, 64, msg_id),
                    (VALUE_IN, 0, 4, 0), (MEMREF_INOUT, 0, size, body_id)])
        ret = struct.unpack_from("<I", out, 12)[0]
        return (ret, *struct.unpack_from("<II", msg, 128))

    for command, size, label in ((1000, 544, "DETECT_SENSOR"), (1001, 344, "INIT"),
                                 (1005, 100, "INIT_FINISHED"), (1089, 5496, "GET_DEV_INFO")):
        body_id, body = shm(fd, size)
        print(f"{label}: sending", flush=True)
        ret, status, dead = invoke(command, size, body_id)
        print(f"{label}: ret={ret:#x} status={status} ta_dead={dead}", flush=True)
        if command == 1089:
            data = bytes(body[: size])
            words = [w.decode() for w in __import__("re").findall(rb"[ -~]{4,}", data)]
            print("  strings:", words[:12])
            print("  head:", data[96:160].hex())
        if ret or status or dead:
            raise SystemExit(1)

    if "--touch" not in sys.argv:
        return
    for command, size in ((1014, 612), (1010, 120)):  # SET_ACTIVE_GROUP 0, AUTHENTICATE
        body_id, body = shm(fd, size)
        ret, status, dead = invoke(command, size, body_id)
        print(f"cmd {command}: ret={ret:#x} status={status} ta_dead={dead}", flush=True)
        if ret or dead:
            raise SystemExit(1)

    size = 327592  # IRQ (1016), milan_an
    body_id, body = shm(fd, size)
    print("waiting for a finger", flush=True)
    last, resend, end = None, False, time.monotonic() + 300
    while time.monotonic() < end:
        if not resend:  # like the HAL: a zeroed request for every new interrupt
            body[:size] = bytes(size)
            struct.pack_into("<I", body, 327013, 0x02000000)
            struct.pack_into("<I", body, 327060, 512)
            struct.pack_into("<I", body, 327580, 1)
        ret, status, dead = invoke(1016, size, body_id)
        # irq_type at 96 (2 down, 4 up, 0x80 image); 100 is the operation (2 = AUTHENTICATE_FF).
        event, state8, r12, step = (struct.unpack_from("<I", body, o)[0] for o in (96, 8, 12, 327580))
        resend = bool(event & 2) and step == 2  # the HAL sends the reply back to get the image
        state = (ret, status, dead, event, state8, r12)
        if state != last:
            last = state
            print(time.strftime("%T"), "ret=%#x status=%d ta_dead=%d event=%#x r8=%d r12=%d" % state, flush=True)
        if ret or dead:
            break
        if state8 == 9:  # the HAL re-arms with AUTHENTICATE here
            auth_id, _ = shm(fd, 120)
            invoke(1010, 120, auth_id)
        time.sleep(0.1)
    body_id, body = shm(fd, 100)
    invoke(1009, 100, body_id)  # CANCEL
    print("done")


if __name__ == "__main__":
    main()
