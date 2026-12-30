#!/usr/bin/env python3
"""Talk to the loaded `gfred` app (run as root on the phone).

Needs qsee-supplicant and qsee-app-loader running. Without options: read-only
bring-up commands only.
  --touch   then authenticate for 5 minutes and log finger events (match verdicts)
  --enroll  enroll one finger, save it and list the enrolled fingers
Templates go through qsee-supplicant into its state directory, nowhere else.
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

    def command(cmd, size, fill=()):
        body_id, body = shm(fd, size)
        for offset, fmt, value in fill:
            struct.pack_into(fmt, body, offset, value)
        ret, status, dead = invoke(cmd, size, body_id)
        print(f"cmd {cmd}: ret={ret:#x} status={status} ta_dead={dead}", flush=True)
        if ret or dead:
            raise SystemExit(1)
        return status, body

    def irq_loop(seconds, on_event):
        """Pump IRQ (1016) like the HAL; on_event(body, event) returns True to stop."""
        size = 327592  # milan_an
        body_id, body = shm(fd, size)
        last, resend, end = None, False, time.monotonic() + seconds
        while time.monotonic() < end:
            if not resend:  # like the HAL: a zeroed request for every new interrupt
                body[:size] = bytes(size)
                struct.pack_into("<I", body, 327013, 0x02000000)
                struct.pack_into("<I", body, 327060, 512)
                struct.pack_into("<I", body, 327580, 1)
            ret, status, dead = invoke(1016, size, body_id)
            # irq_type at 96 (2 down, 4 up, 0x80 image); 8 turns 9 when the operation ends.
            event, state8, r12, step = (struct.unpack_from("<I", body, o)[0] for o in (96, 8, 12, 327580))
            resend = bool(event & 2) and step == 2  # the HAL sends the reply back to get the image
            if event & 0x80 and r12 == 1064:
                # MATCH_FAIL_AND_RETRY: the HAL resends this reply with step 2 and the
                # word at 327588 zeroed, and gets a match or 1006 (NOT_MATCH) back.
                struct.pack_into("<II", body, 327580, 2, 0)
                struct.pack_into("<I", body, 327588, 0)
                resend = True
            state = (ret, status, dead, event, state8, r12)
            if state != last:
                last = state
                print(time.strftime("%T"), "ret=%#x status=%d ta_dead=%d event=%#x r8=%d r12=%d" % state, flush=True)
            if ret or dead:
                raise SystemExit(1)
            if on_event(body, event, state8):
                return True
            time.sleep(0.1)
        return False

    for command_id, size, label in ((1000, 544, "DETECT_SENSOR"), (1001, 344, "INIT"),
                                 (1005, 100, "INIT_FINISHED"), (1089, 5496, "GET_DEV_INFO")):
        body_id, body = shm(fd, size)
        print(f"{label}: sending", flush=True)
        ret, status, dead = invoke(command_id, size, body_id)
        print(f"{label}: ret={ret:#x} status={status} ta_dead={dead}", flush=True)
        if command_id == 1089:
            data = bytes(body[: size])
            words = [w.decode() for w in __import__("re").findall(rb"[ -~]{4,}", data)]
            print("  strings:", words[:12])
            print("  head:", data[96:160].hex())
        if ret or status or dead:
            raise SystemExit(1)

    # SET_ACTIVE_GROUP: group 0 at 96 and, inferred from the 612-byte size, the
    # 512-byte template directory at 100 (Android's path; qsee-supplicant keeps it
    # under its state directory).
    command(1014, 612, [(96, "<I", 0), (100, "24s", b"/data/vendor_de/0/fpdata")])

    if "--enroll" in sys.argv:
        _, pre = command(1006, 104)  # PRE_ENROLL: challenge at 96
        challenge = bytes(pre[96:104])
        command(1009, 100)  # CANCEL, as the HAL does
        command(1101, 51324, [(64, "<I", 1), (96, "<I", 1)])  # unknown, as the HAL sends it
        # ENROLL: hw_auth_token_t at 106 (version 0, challenge, user id, authenticator
        # id, type and timestamp big-endian, HMAC). gfred does not check the HMAC.
        auth_token = struct.pack("<B8sQQ", 0, challenge, 1, 0) + struct.pack(">IQ", 1, int(time.monotonic() * 1000)) + bytes(32)
        command(1007, 176, [(106, f"{len(auth_token)}s", auth_token)])
        print("enrolling: touch and lift the sensor until 'remaining 0'", flush=True)
        finger = []

        def enroll_event(body, event, state8):
            if event & 0x80:  # finger id at 326852, samples still needed at 326856
                fid, left = struct.unpack_from("<II", body, 326852)
                print(f"  image: finger {fid:#010x}, remaining {left}", flush=True)
                if state8 == 9 and left == 0:
                    finger.append(fid)
                    return True
            return False

        if not irq_loop(600, enroll_event):
            command(1009, 100)
            raise SystemExit("enrollment timed out")
        command(1012, 108, [(100, "<I", finger[0])])  # SAVE
        _, listing = command(1015, 180)  # ENUMERATE: count at 96, ids from 140
        count = struct.unpack_from("<I", listing, 96)[0]
        print("enrolled:", [hex(struct.unpack_from("<I", listing, 140 + 4 * i)[0]) for i in range(min(count, 10))])
        command(1011, 104)  # authenticator id, as the HAL does

    if "--touch" in sys.argv:
        command(1010, 120)  # AUTHENTICATE
        print("waiting for a finger", flush=True)

        def auth_event(body, event, state8):
            if event & 0x80:  # verdict in word 12: 0 = match, 1064 = no match, retry
                verdict = struct.unpack_from("<I", body, 12)[0]
                fid = struct.unpack_from("<I", body, 326852)[0]
                print("  MATCH, finger %#010x" % fid if verdict == 0 else
                      "  retry (1064)" if verdict == 1064 else f"  no match ({verdict})", flush=True)
                if verdict == 0:
                    # AUTHENTICATE_FINISH, as the HAL sends it after every match (same
                    # constants in all four traced matches): runs the TA's feature study.
                    command(1086, 120, [(100, "<I", 2), (104, "<I", 0x80), (108, "<I", 0), (112, "<I", fid)])
            if state8 == 9:  # the HAL re-arms with AUTHENTICATE here
                command(1010, 120)
            return False

        irq_loop(300, auth_event)
        command(1009, 100)  # CANCEL
    print("done")


if __name__ == "__main__":
    main()
