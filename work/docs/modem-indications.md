# The QMI indications ModemManager never got

Static analysis (2026-12-30) of the three requests behind the slow modem startup.
Marks: **seen** (in source, a library or a trace), **inferred**, **unknown**.
Nothing here was run on Linux.

Line numbers are from the unmodified ModemManager tree (`mm-shared-qmi.c`), the
libqmi tree (commit `1cad485`), and
[`location-apis-qcom`](https://github.com/qualcomm-linux/location-apis-qcom),
branch `location.lnx.0.0`, commit `aa950a7`. Android libraries are from the
phone's `/vendor/lib64`.

## Verdict

| Request | Cause | Now |
|---|---|---|
| PDC carrier configuration | Unknown. Not a missing PDC registration (inferred) | Keep skipped; run test 1 |
| LOC get SUPL server | Unknown. No sender found in Android's HAL | Keep skipped; run test 3 |
| LOC get predicted orbits source | Unknown. No sender found in Android's HAL either | Keep skipped; run test 2 |

## What ModemManager sends

All three are asynchronous: a response comes first, then an indication with the
data. ModemManager connects the indication handler only after the response.

| Step | Message | Waits for | Timeout |
|---|---|---|---|
| PDC list | `0x24` List Configs (token, type = software) | indication `0x24`: result, Configs `0x11` | 5 s, covering the next step too |
| PDC info | `0x28` Get Config Info, once per config | indication `0x28` per token: size `0x11`, description `0x12`, version | the same 5 s |
| PDC selected | `0x22` Get Selected Config | indication `0x22`: result, Active Id `0x11` | 5 s |
| SUPL | LOC `0x43` Get Server: type `0x01` = UMTS SLP (3), address type `0x10` = IPv4 and URL (5) | indication `0x43`: status, IPv4 or URL | 10 s |
| Orbits | LOC `0x36` Get Predicted Orbits Data Source (no TLV) | indication `0x36`: status, sizes `0x10`, server list `0x11` | 10 s |

Seen: `load_carrier_config_step` and the `*_ready` callbacks around
`mm-shared-qmi.c:2924-3297`; `loc_get_server_ready` and `loc_load_supl_server`
around `:5380-5450`; `mm_shared_qmi_location_load_supported_assistance_data`
around `:7640`. Message ids: `data/qmi-service-pdc.json`, `qmi-service-loc.json`.

Setup before them (seen):

- **Clients.** ModemManager allocates one LOC and one PDC client with the other
  services (`mm-broadband-modem-qmi.c:14568`). On QRTR a client is its socket.
- **No registration.** No LOC Register Events (`0x21`) before the two LOC
  requests; it sends that later, for GPS start and for time and position
  injection. PDC Register (`0x20`) is sent only for profile refresh reporting
  (`mm-broadband-modem-qmi.c:7151`), which is a different step.
- **No subscription binding.** These PDC and LOC requests carry none. The second
  modem object of our fork does not change that; the plugin skips all three.

## Ruled out: the handler being connected too late

qmicli connects its handler before sending, ModemManager after the response, so a
race looked likely. libqmi emits indications from an idle source
(`qmi-device.c:1715`, `G_PRIORITY_DEFAULT`) and completes responses with
`g_simple_async_result_complete_in_idle` (`qmi-device.c:252`). A small GLib
script reproducing that order (response, then indication) ran the response
callback first, so the handler is in place in time (seen for GLib 2.90.3).

One case remains: an indication that arrives **before** its response would be
emitted first and lost. qmicli would not notice. In the Android trace the LOC
response always came first (seen); PDC order is unknown.

## Open GPS HAL

- `locClientOpen` (`loc_api_v02_client.cpp:2080-2180`) creates the QMI client and
  at once sends Register Events (`:2136`) with client string `HAL`, client type
  AFW, and "position request notification" off. The master client re-registers as
  `MHAL` (`locClientRegisterEventMask`, `:1207`; `LocApiV02::registerEventMask`,
  `LocApiV02.cpp:586`). The trace shows that `MHAL` message.
- The HAL has **no caller** of Get Server (`0x43`) or Get Predicted Orbits Data
  Source (`0x36`). Both appear only in the client library's size and name tables
  (seen: `loc_api_v02_client.cpp:357,409,1902,1908`).
- The phone's `libloc_api_v02.so` agrees (seen, `llvm-objdump`). Of its 74 calls
  to `locSyncSendReq`, `loc_sync_send_req` and `locClientSendReq`, 71 load a
  constant request id and none of those is `0x43` or `0x36`; no instruction in
  the library moves either value into a `w` register. The other three calls take
  the id from a variable. The runtime trace began with the HAL already running,
  so it says nothing about boot.
- Orbit server URLs reach Android unasked, inside the event "inject predicted
  orbits request" (`LocApiV02.cpp:2230` mask, `:5168-5189` URLs).

So there is no Android sequence to copy for these two. The HAL gives no rule that
ties a "get" indication to an event mask. The earlier guess (register events
first) is weak: `qmicli --loc-get-operation-mode` gets its indication without
registering.

## Android PDC (`libqcrilNr.so`)

- `pdc_init()` calls `qmi_client_init_instance` with `qmi_pdc_unsol_ind_cb`.
- Request ids found at the send call sites (`llvm-objdump`): `0x22`-`0x28`,
  `0x2A`-`0x2C`, `0x2E`. **No `0x20`** among them, so qcril appears to get these
  indications without registering (inferred: a send built another way would be
  missed).
- Handlers: `qcril_qmi_pdc_list_configs_ind_hdlr`,
  `..._get_config_info_ind_hdlr`, `..._get_selected_config_ind_hdlr`.
- `qmi_pdc_list_configs_follow_up_request` exists, so a list may take more than
  one request on some path (unknown when).
- PDC was not traced at runtime.

A 5.5 s wait is one 5 s timeout. It does not say which of the three PDC steps
failed. One possibility (guess): many configs, and the Get Config Info round
does not finish within the 5 s it shares with List Configs.

## Tests to run on Linux

Run as root with ModemManager running; all three only read.

1. PDC, with handlers connected before sending:

   ```sh
   time qmicli -v -d qrtr://0 --pdc-list-configs=software
   ```

   Output arrives: note the config count, the duration and whether each response
   precedes its indication. Over 5 s means raise the timeout; an indication
   before its response means connect the handlers before the request. No
   indication at all: the modem or libqmi's request is the problem.

2. Orbits:

   ```sh
   qmicli -v -d qrtr://0 --loc-get-predicted-orbits-data-source
   ```

3. SUPL server (qmicli has no option for it). Save next to
   `tools/sim2-probe.py`, run with and without an argument (the argument
   registers events first, as the HAL does):

   ```python
   import runpy, socket, struct, sys, time
   p = runpy.run_path("sim2-probe.py")
   s = socket.socket(socket.AF_QIPCRTR, socket.SOCK_DGRAM)
   addr = p["lookup"](0x10)  # LOC
   def send(txn, msg, *tlvs):
       body = b"".join(struct.pack("<BH", k, len(v)) + v for k, v in tlvs)
       s.sendto(struct.pack("<BHHH", 0, txn, msg, len(body)) + body, addr)
   if sys.argv[1:]:
       send(1, 0x21, (0x01, struct.pack("<Q", 0x6060A248)), (0x10, b"HAL"))
   send(2, 0x43, (0x01, struct.pack("<I", 3)), (0x10, b"\x05"))
   start = time.time()
   s.settimeout(1)
   while time.time() - start < 15:
       try:
           flags, msg, tlvs = p["parse"](s.recv(4096))
       except TimeoutError:
           continue
       if msg in (0x21, 0x43):  # 2 = response, 4 = indication
           print(f"{time.time() - start:.3f} type={flags} msg={msg:#x}",
                 {k: v[:4].hex() for k, v in tlvs.items() if k in (1, 2)})
   ```

If tests 2 and 3 get indications, the fault is in ModemManager's timing or
state at startup (for example asking before the location engine is ready,
unknown). Then restore one request at a time with `--debug` and read the order.

## Cost of skipping

- Carrier configuration: ModemManager does not show the active config's name.
- SUPL: the current server is not shown; setting it is a separate request and
  stays.
- Predicted orbits: more than the address is lost. That callback is also where
  ModemManager declares XTRA support and subscribes to the modem's time and
  position injection requests (`mm-shared-qmi.c:7575`). With it skipped, assisted
  data injection is not offered (seen in source). If test 2 fails for good, the
  plugin should provide XTRA support without this request.
