"""FX30 (ILME-FX30) firmware 6.01: apply, or put back, the open-gate state in the camera's MEMORY.

  python fx30_apply.py apply    [--no-screen] [--no-meta] [--variant-b] [--ddxbase] [--dry-run]
  python fx30_apply.py putback  [--no-screen] [--variant-b] [--ddxbase] [--dry-run]
  python fx30_apply.py switch-to-b | switch-to-a  [--dry-run]         (A/B test of the sensor step, in the same power-on)
  python fx30_apply.py apply --57 [--no-screen] [--no-meta] [--ddxbase] [--dry-run]   5.7K: a real 5760x3840 file, 300 Mbps, no B pictures (NOT RUN)
  python fx30_apply.py putback --57 [--no-screen] [--ddxbase] [--dry-run]
  python fx30_apply.py screen | screen-putback  [--dry-run]
  python fx30_apply.py playback | playback-putback  [--dry-run]      (optional, NOT RUN ON ANY CAMERA: in-camera playback)
  python fx30_apply.py flash | flash-putback | flash-check  [--dry-run]   (NOT RUN ON ANY CAMERA: an external flash with the electronic shutter)
  python fx30_apply.py cardspeed | cardspeed-putback | cardspeed-check  [--dry-run]   (NOT RUN ON ANY CAMERA: no card-speed check, e.g. V90 for S-I)
  python fx30_apply.py ddxbase | ddxbase-putback | ddxbase-check  [--dry-run]   (OFFLINE-EMULATED ONLY, NOT YET RUN ON A PHYSICAL FX30: open-gate dead/hot-pixel fix)
  every one also takes --selftest (each step's self-test, nothing sent), --replug and --movie-check (below)

ONE USB SESSION (2026-11-29): every step of a run goes to the camera in ONE service session (one_session.py): one wait for the camera as a
USB drive, no unplugging between steps. A run that writes the open-gate, screen, switch or playback steps starts that session with the
kit's READ-ONLY check (check_readonly's library): nothing is written unless it says VERDICT READY; the flash and card-speed steps start it
with the same check, which must show the 6.01 software (identity lines all SAME), as their saved check did. So no separate check_readonly
run is needed first. Each step is still the pinned library, run by fx30_run.py's own per-library code; the session stops at the first step
that does not end in DONE or NOTHING TO DO (READY or APPLIED for flash-check and cardspeed-check). Before the camera, the whole plan runs on
the simulated camera. NOT RUN ON AN FX30 YET (it ran on an A7 IV and an FX2).
  putback        stays one USB session per step: which put back runs next depends on what the camera answered (OTHER_PUTBACK).
  --replug       the old way for every run: each step in its own USB session, with an unplug and replug in between (and the newest
                 saved check_readonly must say READY, or show the 6.01 software, first)
  --movie-check  after apply, screen or a switch: the closing read-only session in Movie (a second connection; see below). Off by default.
  --dry-run / --selftest also run the whole plan as ONE simulated session (not with --replug, not for putback).

THE EXTERNAL-FLASH TEST (session HS1, 2026-11-27; modding/FX30_FLASH_ENABLE.md; independent of the open-gate steps):
  flash          one step, F19 (design fx30flash_v2), in the main application's memory: the shutter-type rules take the ZV-E1's path (two
                 pointer slots: with the electronic shutter the camera calls 'invalid' instead of 'electronic', which is what forces Flash
                 Mode off), the twelve flash menu flags of the FX30's class are set as the FX3's, and three key codes of libObj.so's copy of
                 the shoe table map a Sony flash to the FX3's codes instead of 'not supported'. The rule change takes effect at the next
                 switch to Movie and back to P/A/S/M (emulated: build/emu_exclusion_fx30.py); the script says so.
  flash-putback  F20: puts those 17 sites back (the flash ban returns at the next switch to Movie and back).
  flash-check    F18: READ-ONLY, what those sites hold now (READY / APPLIED / NOT READY), the shoe table's state and the shoe object's
                 first bytes, for the report. Run it once with the flash on the camera and switched on.
  They need a saved read-only check of this kit (check_readonly or dump_info) whose identity lines are all SAME; they do not need the
  open-gate sites to be stock.

THE CARD-SPEED STEP (session MR1, 2026-11-27; modding/CARD_SPEED_CHECK.md; independent of the open-gate and flash steps):
  cardspeed          one step, V19 (design cardspeed_off_fx30_v1): two instructions of libmpr.so's RateCheck::GetMediaTransferRateInh become
                     NOPs, so the camera no longer compares the card's speed with the movie setting: XAVC S-I (V90 or CFexpress VPG200 in
                     Sony's tables), 200 Mbps XAVC HS/S (V60), 100 Mbps (V30) and the rest are allowed on any card the camera mounts,
                     including an NVMe drive in a CFexpress Type A adapter (the camera rates a card without VPG at 240 Mbps, the V30 level).
                     A setting missing from Sony's tables is still refused. A card that cannot keep up stops the recording with the
                     camera's own card-write error.
  cardspeed-putback  V20: the two stock instructions back.
  cardspeed-check    V18: READ-ONLY, what the two sites hold now (READY = stock, APPLIED = no card-speed check, NOT READY).
  Same rule as the flash commands: a saved read-only check of this kit whose identity lines are all SAME.

The FX30 port (2026-11-26) of the open-gate state that works on the A7 IV, A7S III and FX3: a true 3840x2560 file of the 3:2 area of
the sensor, shown at 3:2 on the rear screen. How it is built (modding/FX30_PORT.md):
  - The FX30 reads its 4K (6K-oversampled) picture from a 5952x3348 window of the sensor. The window is set in two places: seven sensor
    registers (the register matrix's column 1: first row, number of line pairs, the phase-detect rows, the lead-in) and the tables and
    records that tell the image processor what the sensor sends. L5 makes the window 5952x3968 (3:2) from row 94 in BOTH, in the five
    drive modes that share the 4K picture records (0x820, 0x880, 0x890, 0x8c0, 0x8d0), keeps the 4K mode's own sensor mode and line
    timing, and squeezes the picture into the stock 4336x2438 first-stage picture (the A7 IV's ogsq_v3 method).
  - KIT v1 (ran on three FX30s, 2026-11-25/26) changed the tables and records but not the sensor's registers: every step applied, the file was
    3840x2560, but the sensor still sent 3348 rows, so the picture filled only the top 2160 rows (black below) with a shifting blue cast.
    KIT v2 writes the registers too. v2 RECORDS ON FX30s (the repo's issues, 2026-11-26/27: NTSC and PAL, XAVC S 4K 24p / 25p: the whole
    3840x2560 picture with right colours; XAVC HS 4:2:2 restarts the camera when recording starts; the power switch removes the image
    processor's part of the patch after about ten seconds off and leaves the encoder's part).
  - L16 makes the 4K output 3840x2560; L19 sets up the encoder and the MP4 headers for it (the FX3 kit's encoder step, moved);
  - S16 shows the 3:2 picture on the rear screen and sets the camera's own De-Squeeze Display ratios for it (the FX3 kit's screen step).
  - No raw-write-buffer step: the FX30's stock buffer already holds the taller first stage.

  apply    four steps (after the read-only check, in one USB session): L5 sensor side (ogsq_fx30_v2), L16 output size (outsz2560_fx30_v1), L19 encoder side
           (ogfile2560_hs_s_fx30_v2), S16 rear screen at 3:2 with the focus frames and De-Squeeze Display set for the 3:2 picture
           (lcd32dsq_fx30_v1). --no-screen leaves out S16; --no-meta uses N19 (the MP4 headers keep 3840x2160). A step that finds
           its bytes already applied says NOTHING TO DO and counts as passed.
  putback  the reverse: S17, L20, L17, L6 (--no-screen leaves out S17). A cold boot (battery out for 10 seconds) also undoes everything.
           If L6 finds that the sensor side holds variant B, it writes nothing and the script runs B6 instead (--variant-b: B6 straight away).
  5.7K (apply --57; added 2026-11-28, NOT RUN ON ANY FX30): the A7 IV's real 5760x3840 state on the FX30. The sensor window is the 4K open
           gate's (5952x3968 from row 94, which records on FX30s). What differs from the 4K apply:
             K5   the two picture records: the first-stage scaler gives 5760x3840 instead of 4336x2438 (real 5.7K rows and columns);
             K16  four scaler units, a 30.8 MB output buffer, the output size 5760x3840 (in L16's place);
             K19  the encoder on both cores, 300 Mbps on the 100M record settings, I and P pictures only (no B pictures), and MP4 headers
                  that say 5760x3840 (M19 with --no-meta: the headers keep 3840x2160);
             S16  the same screen step.
           It is a state of its own: start from a cold boot, not from an applied 4K open gate. putback --57 runs S17, K20, K17, K6; a plain
           putback finds the 5.7K steps too (each 4K put back that wrote nothing is followed by its 5.7K twin). The closing session reads
           with the 5.7K twin of the dump (dump57), to which this state is READY.
  VARIANT B of the sensor step (an A/B test; apply --variant-b, or switch-to-b after a normal apply): ogsq_fx30_v2b is ogsq_fx30_v2 with the
           two values a tester reported clean colour with (repo issue 1): first phase-detect row = window row + 51 = 145 instead of 121,
           read-out length 2020 instead of 2014. Sensor registers, picture records and every other step are the same. A is the default
           because its values follow the rule every stock mode obeys; B is for the case that A gives a full picture with wrong colour.
           switch-to-b = L6 then B5; switch-to-a = B6 then L5 (with --movie-check both end with the read-only session in Movie).
  screen / screen-putback   only the screen step (S16) or its put back (S17).
  playback / playback-putback   only the playback step (P29) or its put back (P30), NOT RUN ON ANY CAMERA. Like the FX3, the FX30 opens
           every playback decoder at 4096x2160, so a 3840x2560 clip is expected not to play ("Unable to display"). P29 makes it open the A7 IV's
           7690x4320 channel with its memory (avdec8k_fx30_v1). It changes four instructions of av-cam.bin (kernel code) and one table word;
           the library refuses unless the processors' caches can be made to fetch the new instructions. Independent of the open-gate steps.

The closing session (apply, screen and the switches; --movie-check only since 2026-11-29): the script asks for Movie and an unplug and replug
and runs the read-only dump itself, which reads
the window the SENSOR is programmed for, what the five stored records say, whether the two agree, the panel type, and the screen state.
Nothing is written in that session. The sensor gets its registers when the camera sets the movie mode: enter Movie AFTER the apply.

Rules it keeps:
- It writes only after the read-only check of this kit says VERDICT READY (the flash and card-speed steps: shows the 6.01 software): in the
  same session (the default), or, with --replug and for putback, the newest saved check_readonly.
- It stops at the first step that does not end in DONE or NOTHING TO DO, and says what state that leaves.
- Each step is one pinned library; the runner (fx30_run.py) refuses any other bytes (in one session: each write must be that step's
  pinned library, in the planned order).
Nothing is written to a firmware file or to the camera's settings. What is written lives in the running camera's memory. A cold
boot (battery out for 10 seconds) removes it. On the A7S III the power switch removed it as well, so keep the FX30 switched on from
the first step to the last.
"""
import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "CT1_usb_first_contact"))
sys.path.insert(0, str(HERE))
import ct1_common as c  # noqa: E402
import fx30_run  # noqa: E402

FIRMWARE = fx30_run.FIRMWARE
STEPS = {"apply": ("L5", "L16", "L19"), "putback": ("L20", "L17", "L6"), "screen": ("S16",), "screen-putback": ("S17",),
         "playback": ("P29",), "playback-putback": ("P30",), "switch-to-b": ("L6", "B5"), "switch-to-a": ("B6", "L5"),
         "flash": ("F19",), "flash-putback": ("F20",), "flash-check": ("F18",),
         "cardspeed": ("V19",), "cardspeed-putback": ("V20",), "cardspeed-check": ("V18",),
         "ddxbase-check": ("E15",), "ddxbase": ("E15", "D16", "E16"), "ddxbase-putback": ("E17", "D17"),
         "ibis-roll-lock": ("I16",), "ibis-roll-lock-putback": ("I17",),
         "vol-hstype": ("VH41",), "vol-hstype-putback": ("VH42",),
         "apply57-vol": ("K5", "KV43", "K19"), "putback57-vol": ("K20", "KV44", "K6"),
         "awbprio": ("AW16",), "awbprio-putback": ("AW17",),
         "awbprio-88": ("AE16",), "awbprio-88-putback": ("AE17",),
         "lut-custom-keys": ("LK16",), "lut-custom-keys-putback": ("LK17",),
         "opengate-zpd-fix": ("ZP16",), "opengate-zpd-fix-putback": ("ZP17",),
         "oversampled-1080p60": ("HD16",), "oversampled-1080p60-putback": ("HD17",),
         "vdsq-proto": ("VD16",), "vdsq-proto-putback": ("VD17",),
         # Wave 24A opt-in parity (OFFLINE-EMULATED ONLY; histogram-level-overlay is NO_PATH on FX30)
         "lcd-display-cal": ("DC16",), "lcd-display-cal-putback": ("DC17",),
         "desqueeze-photo-protect": ("DP16",), "desqueeze-photo-protect-putback": ("DP17",),
         "video-nr-off": ("VN16",), "video-nr-off-putback": ("VN17",),
         "og-remaintime-300m": ("RT16",), "og-remaintime-300m-putback": ("RT17",),
         "hfr-fallback": ("HF16", "HM16"), "hfr-fallback-putback": ("HM17", "HF17")}
FLASH = ("flash", "flash-putback", "flash-check")
CARDSPEED = ("cardspeed", "cardspeed-putback", "cardspeed-check")
DDXBASE = ("ddxbase", "ddxbase-putback", "ddxbase-check")
IBISROLL = ("ibis-roll-lock", "ibis-roll-lock-putback")
VOL_HSTYPE = ("vol-hstype", "vol-hstype-putback")
AWBPRIO = ("awbprio", "awbprio-putback", "awbprio-88", "awbprio-88-putback")
LUTCK = ("lut-custom-keys", "lut-custom-keys-putback")
ZPD_FIX = ("opengate-zpd-fix", "opengate-zpd-fix-putback")
HD1080 = ("oversampled-1080p60", "oversampled-1080p60-putback")
VDSQ_PROTO = ("vdsq-proto", "vdsq-proto-putback")
W24A = ("lcd-display-cal", "lcd-display-cal-putback", "desqueeze-photo-protect", "desqueeze-photo-protect-putback", "video-nr-off", "video-nr-off-putback", "og-remaintime-300m", "og-remaintime-300m-putback", "hfr-fallback", "hfr-fallback-putback")
INDEPENDENT = FLASH + CARDSPEED + DDXBASE + IBISROLL + VOL_HSTYPE + AWBPRIO + LUTCK + ZPD_FIX + HD1080 + VDSQ_PROTO + W24A        # steps that need only the identity lines of a saved check, not the open-gate sites stock
READ_ONLY = ("flash-check", "cardspeed-check", "ddxbase-check")
VARIANT_B = {"L5": "B5", "L6": "B6"}             # --variant-b: the sensor step and its put back
# --57 defaults to volatile KV43/KV44 (zero write to persistent 0x0155d630 / BKID 0x00030072, fx30#31).
# Pass --legacy-nvram-k16 only if you explicitly want the legacy persistent K16/K17 path.
K57 = {"L5": "K5", "L16": "KV43", "L19": "K19", "N19": "M19", "L20": "K20", "L17": "KV44", "L6": "K6"}
K57_LEGACY = {"L5": "K5", "L16": "K16", "L19": "K19", "N19": "M19", "L20": "K20", "L17": "K17", "L6": "K6"}
# putback: a put back that wrote nothing because another variant or state is in memory is followed by the others' put back, in this order
OTHER_PUTBACK = {"L6": ("B6", "K6"), "B6": ("L6", "K6"), "K6": ("L6", "B6"), "L20": ("K20",), "K20": ("L20",), "L17": ("KV44", "K17"), "KV44": ("K17", "L17"), "K17": ("KV44", "L17")}
RUNNER = HERE / "fx30_run.py"
LISTER = HERE.parent / "CT1_usb_first_contact" / "ct1_stage2_service.py"
STILL = "a still-image mode (press MODE, choose Program Auto, Aperture Priority, Shutter Priority or Manual Exposure with the control wheel, press its centre)"
MOVIE = "Movie (press MODE, choose Movie with the control wheel, press its centre; File Format XAVC S 4K, 24p (25p under PAL))"


def say(text=""):
    print(text, flush=True)


def sessions():
    """Saved sessions of this kit, newest first: (folder, manifest)."""
    root = c.PRIVATE_ROOT
    out = []
    if root.is_dir():
        for folder in sorted((p for p in root.iterdir() if p.is_dir() and p.name.startswith("CT6_")), reverse=True):
            try:
                out.append((folder, json.loads((folder / "manifest.json").read_text(encoding="utf8"))))
            except (OSError, ValueError):
                continue
    return out


def last_check():
    """The newest saved read-only check of this kit that fetched a result: (folder name, ready?) or None. A check that stopped before the
    camera answered says nothing and is skipped. A check made with another kit does not count: its header is not this helper's."""
    for folder, man in sessions():
        res = man.get("results", {})
        f = (res.get("ct6", {}).get("result") or {}).get("s3")
        if res.get("which") in ("check", "dump", "check57", "dump57") and f:       # a dump makes every check the check makes; the 5.7K twins count
            current = "fx30read_v2 " in f.get("header", "") and "ILME-FX30 6.01" in f.get("header", "")
            return folder.name, current and bool(f.get("ready")) and not f.get("identity_differs")
    return None


def last_identity():
    """For the flash steps: the newest saved read-only check or dump of this kit that fetched a result: (folder name, its identity lines all
    SAME?) or None. The open-gate sites may be stock or applied: the flash step's own library checks every byte it relies on."""
    for folder, man in sessions():
        res = man.get("results", {})
        f = (res.get("ct6", {}).get("result") or {}).get("s3")
        if res.get("which") in ("check", "dump") and f:
            current = "fx30read_v2 " in f.get("header", "") and "ILME-FX30 6.01" in f.get("header", "")
            return folder.name, current and not f.get("identity_differs") and bool(f.get("identity_same"))
    return None


def last_result_sha():
    """The SHA-256 of the result the newest session fetched: the runner deletes a result left on the RAM disk only if it has this hash."""
    for _, man in sessions():
        try:
            return man["results"]["ct6"]["result"]["sha256"]
        except (KeyError, TypeError):
            continue
    return None


def usb_state():
    r = subprocess.run([sys.executable, "-I", "-B", str(LISTER), "--list"], capture_output=True, text=True, encoding="utf8", errors="replace", cwd=str(LISTER.parent))
    import re
    m = re.search(r"libusb sees: (\d+) Sony mass-storage device\(s\).*?, (\d+) Sony service device\(s\)", r.stdout)
    if not m:
        return "other"
    return "drive" if int(m.group(1)) == 1 and int(m.group(2)) == 0 else "service" if int(m.group(2)) else "other"


def wait_for_drive(first, timeout=600):
    asked, end = False, time.time() + timeout
    while usb_state() != "drive":
        if not asked:
            say()
            if first:
                say("The camera is not showing as a USB drive. Turn it on, in %s, connect USB (USB Connection Mode: Mass Storage)." % STILL)
            else:
                say(">>> Unplug the USB cable from the camera and plug it in again.")
                say(">>> Do NOT power the camera off or pull the battery: that would leave the steps half done.")
            say("Waiting for the camera (Ctrl+C to stop) ...")
            asked = True
        if time.time() > end:
            return False
        time.sleep(2)
    return True


def wait_for_replug(timeout=900):
    """Wait until the camera has been unplugged and shows up as a USB drive again. False on timeout."""
    end = time.time() + timeout
    while usb_state() != "other":                    # still plugged in, as a drive or in service mode
        if time.time() > end:
            return False
        time.sleep(1)
    while usb_state() != "drive":
        if time.time() > end:
            return False
        time.sleep(2)
    return True


def movie_session(dump="dump"):
    """The closing read-only session, taken in movie mode (dump57 after the 5.7K apply: the dump to which that state is READY)."""
    say()
    say("=" * 78)
    say("One more session, and it only READS: it records what the camera holds after the apply, for the report.")
    say(">>> 1. Unplug the USB cable.")
    say(">>> 2. Set %s." % MOVIE)
    say("       Look at the rear screen for five seconds and remember it: the whole 3:2 picture, or anything odd (lines, colours, black parts)?")
    say(">>> 3. Plug the USB cable in again, still in Movie.")
    say(">>> Do NOT switch the camera off: on the A7S III the power switch removed the patch.")
    say("Waiting for the unplug and the replug (Ctrl+C to stop; the patch stays applied either way) ...")
    if not wait_for_replug():
        say("The camera did not come back as a USB drive. The steps are applied all the same.")
        return
    cmd = [sys.executable, "-I", "-B", str(RUNNER), dump, "--go", "--firmware-shown", FIRMWARE]
    clear = last_result_sha()
    if clear:
        cmd += ["--clear-result", clear]
    rc = subprocess.run(cmd).returncode
    which, f = step_outcome()
    say()
    if rc or which != dump or not f:
        say("The read-only session did not finish. The steps are applied all the same.")
        return
    decoded = f.get("decoded") or {}
    wins = decoded.get("design_mode_windows") or {}
    w = wins.get("0x8c0")
    if w:
        say("The 4K 24p mode's stored record describes a %d-row window from sensor row %d (%s; stock 3348 rows from row 406)." % (w["window"][0], w["window"][1], w["state"]))
    sn, sv = decoded.get("sensor_window"), decoded.get("sensor_vs_record") or {}
    if sn:
        say("The SENSOR is programmed for %d rows from row %d (%s)." % (sn["rows"], sn["window_row"], sn["state"]))
        if sv.get("agree") is True:
            say("Sensor and stored records AGREE. (Kit v1 failed here: its sensor stayed on 3348 rows.)")
        elif sv.get("agree") is False:
            say("!! SENSOR AND STORED RECORDS DO NOT AGREE (sensor %s, records %s: %s)." % (sv["sensor"], sv["record"], sv["order"]))
            say("!! The picture will not fill the frame. Please send this folder; do not spend time on test recordings.")
        else:
            say("They were not compared: %s. Was the camera in Movie when you plugged it in? If not, run dump_info once more in Movie." % sv.get("why", "the pages were not read"))
    panel = (decoded.get("display") or {}).get("panel_types")
    if panel:
        say("The rear panel reports type %d (%s; three cameras reported 2, 4:3)." % (panel["rear_0x16295d4"], panel["rear_aspect"]))
    say(">>> Unplug USB now.")


def step_outcome():
    for _, man in sessions():
        f = man.get("results", {}).get("ct6", {}).get("result", {}).get("s3")
        return (man.get("results", {}).get("which"), f) if f else (None, None)
    return None, None


# ------------------------------------------------------------ one USB session (one_session.py, 2026-11-29)

NOT_READY_TEXT = b"fx30read fx30read_v2 check for ILME-FX30 6.01; read-only\n== summary\nVERDICT NOT READY (simulated)\n== done\n"
ALSO_OK = {(k, o) for k in ("F18", "V18", "E15") for o in ("READY", "APPLIED")}      # the flash, card-speed, and ddxbase read-only checks


def check_ready(facts):
    """The read-only check as last_check() reads a saved one: this kit's helper, this camera's software, VERDICT READY. (ok, text)"""
    f = facts.get("s3") or {}
    head = f.get("header", "")
    current = "fx30read_v2 " in head and "ILME-FX30 6.01" in head
    ok = bool(facts.get("header_ok")) and current and bool(f.get("ready")) and not f.get("identity_differs")
    return ok, "%s%s" % (f.get("verdict", "no verdict line"), "" if ok else ": nothing is written unless the read-only check says READY")


def check_identity(facts):
    """For the flash and card-speed steps, as last_identity() reads a saved check: this kit's helper and the 6.01 software (identity lines all
    SAME); the open-gate sites may be stock or applied. (ok, text)"""
    f = facts.get("s3") or {}
    head = f.get("header", "")
    current = "fx30read_v2 " in head and "ILME-FX30 6.01" in head
    ok = bool(facts.get("header_ok")) and current and not f.get("identity_differs") and bool(f.get("identity_same"))
    return ok, ("the 6.01 software (%d identity lines SAME)" % f.get("identity_same", 0) if ok else
                "%s: not the 6.01 software of this kit (%d identity lines differ); nothing is written" % (f.get("verdict", "no verdict line"), f.get("identity_differs", 0)))


def one_session_plan(steps, gate):
    """The read-only check first when the run needs one (nothing is written unless it passes), then the steps."""
    return (("check",) if gate else ()) + tuple(steps)


def kit_adapter(plan, identity=False):
    import one_session as osn
    return osn, osn.KitAdapter(fx30_run.R, fx30_run.c, fx30_run, also_ok=ALSO_OK, check_ok=check_identity if identity else check_ready,
                               name="fx30_one_session_%dsteps" % len(plan))


def one_session_selftest(plan, identity=False):
    """The whole plan as ONE session on the simulated camera (one_session.selftest). Nothing is sent to any device."""
    osn, ad = kit_adapter(plan, identity)
    libs = osn.libraries(plan, ad)
    good, bad = osn.selftest(plan, libs, ad)
    if plan[0] == "check":                                         # this kit's gate: a check that does not pass stops before any write
        keep = fx30_run.run_helper
        bad_check = NOT_READY_TEXT if not identity else NOT_READY_TEXT.replace(b"== summary", b"identity (simulated) DIFFERS from the 6.01 update\n== summary")
        fx30_run.run_helper = lambda data: (bad_check, "canned") if fx30_run.WHICH == "check" else keep(data)   # use() puts it in the runner
        try:
            s, sim, stopped = osn.simulate(plan, libs, ad)
        finally:
            fx30_run.run_helper = keep
        writes = [e["name"] for e in s.events if e["kind"] == "service_out"].count("SET_FILE2")
        (good if stopped and writes == 1 else bad).append("the read-only check %s: the session stops after it, no %s step is sent"
                                                          % ("shows other software" if identity else "says NOT READY", "further" if identity else "write"))
    for line in good:
        say("PASS  one session: " + line)
    for line in bad:
        say("FAIL  one session: " + line)
    if bad:
        raise SystemExit("STOP: the one-session self-test failed. Nothing was sent to any device.")
    say("The %d steps in ONE session on the simulated camera: every check passed. Nothing was sent to any device." % len(plan))


def one_session_apply(what, plan, shown, applying, identity=False):
    """Every step in ONE USB session: one wait for the camera, the read-only check first, no replug. Stops at the first step that is not
    done; a step whose undo did not complete always stops."""
    try:
        ready = wait_for_drive(True)
    except KeyboardInterrupt:
        ready = False
    if not ready:
        say()
        say("STOPPED: the camera did not show up as a USB drive. Nothing was sent.")
        raise SystemExit(1)
    osn, ad = kit_adapter(plan, identity)
    libs = osn.libraries(plan, ad)
    say()
    say("All %d steps in ONE USB connection (no replug)%s. Each library is the pinned one; the session stops at the first step that is not"
        % (len(plan), ", the read-only check first" if plan[0] == "check" else ""))
    say("done. Before it, the whole plan runs on the simulated camera, and each library passes its own refusals and self-test.")
    import platform
    res = osn.run_live(plan, libs, ad, shown, first_clear=last_result_sha(),
                       record={"which": "one_session", "model": fx30_run.MODEL, "what": what,
                               "pc": {"platform": platform.platform(), "python": sys.version.split()[0]}})
    rec = res.get("one_session") or {}
    for n, e in enumerate(rec.get("steps", []), 1):
        say("Step %d (%s): %s." % (n, e.get("step"), e.get("text")))
    if rec.get("done") == len(plan):
        return
    n = rec.get("stopped_at")
    say()
    say("STOPPED %s: %s." % ("at step %d (%s)" % (n, plan[n - 1]) if n else "before the first step", res.get("one_session_stop") or "see the lines above"))
    checked = plan[0] == "check" and rec.get("done", 0) >= 1
    written = rec.get("done", 0) - (1 if checked else 0)          # write steps that passed
    if plan[0] == "check" and not checked:
        say("The read-only check did not %s (or did not finish): NOTHING WAS WRITTEN. Its lines are above."
            % ("show the 6.01 software" if identity else "say READY"))
        if not identity:
            say("Start from a cold boot (battery out for 10 seconds) in %s, and run this again." % STILL)
            say("(If an open-gate state of this kit is applied in this power-on, the check says NOT READY: put it back, or pull the battery, first.)")
    elif written == 0:
        say("No step of this run was %s. To be sure of the camera's state: cold boot it (battery out for 10 seconds)." % ("applied" if applying else "put back"))
    else:
        say("Steps before it are %s, the rest are not. To be sure of the camera's state: cold boot it (battery out for 10 seconds)."
            % ("applied" if applying else "put back"))
        say("If the camera does not take a second library in one session, run this again after a cold boot with --replug.")
    ct6 = (rec.get("steps") or [{}])[-1].get("ct6") or {}
    if ct6.get("library_sent") and ct6.get("library_on_camera_after") is not False:
        say("This step's library may still be on the camera's service partition (a cold boot does not remove it). It is not loaded again")
        say("  by itself, and the next run of any launcher of this kit deletes it before doing anything else.")
    say("Please send the newest folders in camera_private.")
    raise SystemExit(1)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("what", choices=sorted(STEPS))
    ap.add_argument("--dry-run", action="store_true", help="show the steps and what each would send; nothing is sent")
    ap.add_argument("--no-screen", action="store_true", help="with apply or putback: without the screen step (S16 / S17)")
    ap.add_argument("--selftest", action="store_true", help="each step's self-test on the simulated camera, and the whole run as ONE simulated session; nothing is sent")
    ap.add_argument("--replug", action="store_true", help="the old way: each step in its own USB session, with an unplug and replug in between "
                                                          "(and the newest saved check_readonly must say READY first); putback always runs so")
    ap.add_argument("--movie-check", action="store_true", help="with apply, screen or a switch: end with the read-only session in movie mode (a second connection)")
    ap.add_argument("--no-movie-session", action="store_true", help="without the closing read-only session: the default since 2026-11-29 (kept for old launchers)")
    ap.add_argument("--no-meta", action="store_true", help="with apply: the encoder step without the MP4 header heights (N19); the headers keep saying 3840x2160")
    ap.add_argument("--variant-b", action="store_true", help="with apply or putback: the sensor step's variant B (B5 / B6: first phase-detect row 145, read-out length 2020)")
    ap.add_argument("--57", dest="k57", action="store_true", help="with apply or putback: the 5.7K state, defaulting to volatile KV43/KV44 (zero NVRAM BKID 0x00030072 write; OFFLINE-EMULATED ONLY). Pass --legacy-nvram-k16 only for legacy persistent K16/K17.")
    ap.add_argument("--legacy-nvram-k16", action="store_true", help="with --57: use legacy persistent K16/K17 (writes 0x0155d630=3 -> NVRAM BKID 0x00030072; breaks HD 240 fps until K17 putback, see fx30#31)")
    ap.add_argument("--ddxbase", action="store_true", help="with apply or putback: also apply/put back ddxbase_fx30_v1 open-gate dead/hot-pixel fix (E15/D16/E16 or E17/D17; OFFLINE-EMULATED ONLY, NOT YET RUN ON A PHYSICAL FX30)")
    ap.add_argument("--ibis-roll-lock", action="store_true", help="with apply/putback/screen/screen-putback: also lock IBIS Roll axis (4-axis Pitch/Yaw/X/Y only, I16/I17; OFFLINE-EMULATED ONLY, NOT YET RUN ON PHYSICAL HARDWARE)")
    ap.add_argument("--zpd-fix", action="store_true", help="with apply/putback/apply57-vol/putback57-vol: also apply/put back opengate_zpd_fix_fx30_v1 (ZP16/ZP17, 7 words in cpapp-b.bin; OFFLINE-EMULATED ONLY)")
    a = ap.parse_args()
    if a.movie_check and a.no_movie_session:
        raise SystemExit("--movie-check and --no-movie-session say opposite things. Nothing was sent.")
    steps = STEPS[a.what]
    if a.k57 and (a.what not in ("apply", "putback") or a.variant_b):
        raise SystemExit("--57 goes with apply or putback, and not with --variant-b. Nothing was sent.")
    if a.legacy_nvram_k16 and not a.k57:
        raise SystemExit("--legacy-nvram-k16 goes with --57. Nothing was sent.")
    if a.variant_b and a.what not in ("apply", "putback"):
        raise SystemExit("--variant-b goes with apply or putback (after a normal apply use switch-to-b). Nothing was sent.")
    if a.variant_b:
        steps = tuple(VARIANT_B.get(k, k) for k in steps)
    if a.no_screen and a.what not in ("apply", "putback", "apply57-vol", "putback57-vol"):
        raise SystemExit("--no-screen goes with apply, putback, apply57-vol, or putback57-vol. Nothing was sent.")
    if a.no_meta and a.what not in ("apply", "apply57-vol"):
        raise SystemExit("--no-meta goes with apply or apply57-vol (the put backs L20 / K20 put back either encoder step). Nothing was sent.")
    if a.no_meta:
        steps = tuple({"L19": "N19", "K19": "M19"}.get(k, k) for k in steps)
    if a.k57:
        steps = tuple((K57_LEGACY if a.legacy_nvram_k16 else K57).get(k, k) for k in steps)
    if a.ddxbase and a.what not in ("apply", "putback", "apply57-vol", "putback57-vol"):
        raise SystemExit("--ddxbase goes with apply, putback, apply57-vol, or putback57-vol (or run ddxbase / ddxbase-putback / ddxbase-check standalone). Nothing was sent.")
    if a.ibis_roll_lock and a.what not in ("apply", "putback", "apply57-vol", "putback57-vol", "screen", "screen-putback"):
        raise SystemExit("--ibis-roll-lock goes with apply, putback, apply57-vol, putback57-vol, screen, or screen-putback (or run ibis-roll-lock / ibis-roll-lock-putback standalone). Nothing was sent.")
    if a.zpd_fix and a.what not in ("apply", "putback", "apply57-vol", "putback57-vol"):
        raise SystemExit("--zpd-fix goes with apply, putback, apply57-vol, or putback57-vol (or run opengate-zpd-fix / opengate-zpd-fix-putback standalone). Nothing was sent.")
    with_screen = not a.no_screen
    if a.what in ("apply", "putback", "apply57-vol", "putback57-vol") and with_screen:
        steps = steps + STEPS["screen"] if a.what in ("apply", "apply57-vol") else STEPS["screen-putback"] + steps
    if a.zpd_fix:
        steps = steps + STEPS["opengate-zpd-fix"] if a.what in ("apply", "apply57-vol") else STEPS["opengate-zpd-fix-putback"] + steps
    if a.ddxbase:
        steps = steps + STEPS["ddxbase"] if a.what in ("apply", "apply57-vol") else STEPS["ddxbase-putback"] + steps
    if a.ibis_roll_lock:
        steps = steps + STEPS["ibis-roll-lock"] if a.what in ("apply", "apply57-vol", "screen") else STEPS["ibis-roll-lock-putback"] + steps
    switching = a.what in ("switch-to-b", "switch-to-a")
    applying = a.what in ("apply", "apply57-vol", "screen", "playback", "ddxbase", "ibis-roll-lock", "vol-hstype", "lcd-display-cal", "desqueeze-photo-protect", "video-nr-off", "og-remaintime-300m", "hfr-fallback") or switching
    closing = a.what in ("apply", "apply57-vol", "screen") or switching   # the closing read-only session in Movie: after the open-gate, screen or switch steps
    extra = [x for k in steps if a.what == "putback" for x in OTHER_PUTBACK.get(k, ())]
    for k in list(steps) + extra:                    # every library must be the pinned one before anything starts
        name, sha, _ = fx30_run.WRITE_STEPS[k]
        p = fx30_run.S3 / name
        if not p.is_file() or c.sha256(p.read_bytes()) != sha:
            raise SystemExit("%s is missing or is not the pinned build. Nothing was sent." % name)
    movie = closing and a.movie_check
    one = not a.replug and a.what != "putback"       # putback: which put back runs next depends on the camera's answer (OTHER_PUTBACK)
    identity = a.what in INDEPENDENT
    plan = one_session_plan(steps, applying or identity)
    say("FX30 6.01, %s: %d steps, %s" % (a.what, len(steps), "one USB session per step, with a replug in between" if not one else
                                          "all in ONE USB session" + (", after the read-only check in the same session" if plan[0] == "check" else "")))
    if one and plan[0] == "check":
        say("  0. check  %s  (library %s...)" % ("the read-only check: nothing is written unless it %s" % ("shows the 6.01 software" if identity else "says VERDICT READY"),
                                                 fx30_run.PINS["check"][1][:16]))
    for n, k in enumerate(steps, 1):
        say("  %d. %s  %s  (library %s...)" % (n, k, fx30_run.WRITE_STEPS[k][2], fx30_run.WRITE_STEPS[k][1][:16]))
    if a.what == "putback" and not a.replug:
        say("  (putback stays one USB session per step: a put back that finds another variant or state writes nothing, and the next one runs)")
    if movie:
        say("  then one read-only session (dump) in Movie: it records the state for the report. Nothing is written in it.")
    elif a.movie_check:
        say("  (--movie-check goes with apply, screen or a switch: there is no closing session after %s)" % a.what)
    if a.dry_run or a.selftest:
        mode = "--selftest" if a.selftest else "--dry-run"
        for k in (plan if one else list(steps) + extra):
            say()
            say("--- %s, %s:" % (k, "its self-test on the simulated camera" if a.selftest else "what the session would send"))
            r = subprocess.run([sys.executable, "-I", "-B", str(RUNNER), k, mode], capture_output=True, text=True, encoding="utf8", errors="replace")
            out = (r.stdout.rstrip() or r.stderr.rstrip()).splitlines()
            say("\n".join(out[-4:] if a.selftest else out))
            if r.returncode or (a.selftest and not any("all checks passed" in x for x in out)):
                raise SystemExit("STOP: %s's %s failed:\n%s" % (k, mode, (r.stderr or r.stdout)[-1200:]))
        if one:
            say()
            one_session_selftest(plan, identity)
        say()
        say("Self-test only: nothing was sent to any device." if a.selftest else "Dry run only: nothing was sent to any device.")
        return
    if one:                                          # the read-only check runs first in the same connection instead of a saved one
        pass
    elif a.what in INDEPENDENT:
        ident = last_identity()
        if ident is None or not ident[1]:
            raise SystemExit("The newest saved read-only check of this kit %s. Run check_readonly first: its identity lines must all say SAME. "
                             "Nothing was sent." % ("does not exist" if ident is None else "(%s) does not show the 6.01 software" % ident[0]))
    else:
        chk = last_check()
        if applying and (chk is None or not chk[1]):
            raise SystemExit("The newest saved read-only check of this kit %s. Run check_readonly first and get VERDICT READY. Nothing was sent."
                             % ("does not exist" if chk is None else "(%s) does not say READY" % chk[0]))
    say()
    if a.what == "flash-check":
        say("This only READS the camera's memory: nothing is written.")
        say("Before you go on: a charged battery and %s. To read the shoe table with a flash attached: fit the flash and switch it on first." % STILL)
    elif a.what == "cardspeed-check":
        say("This only READS the camera's memory: nothing is written.")
        say("Before you go on: a charged battery and %s." % STILL)
    elif a.what == "ddxbase-check":
        say("This only READS the camera's memory: nothing is written.")
        say("Before you go on: a charged battery and %s." % STILL)
    else:
        say("This WRITES into the running camera's memory (not its firmware, not its settings).")
    if a.what in ("flash", "flash-putback"):
        say("The external-flash step is NEW and has NOT RUN ON ANY CAMERA. It changes 17 places in the main application's memory: two pointers of")
        say("  the shutter-type rules, twelve menu flags and three entries of the shoe table. Its library checks every byte around them against")
        say("  the 6.01 files and the whole shoe table first; if anything is not as expected it writes nothing. It does not touch the open-gate")
        say("  steps, the settings or the firmware. A cold boot (battery out for 10 seconds) returns the camera to stock.")
        say("Before you go on: a charged battery, %s, and the flash NOT attached (or switched off)." % STILL)
    elif a.what in READ_ONLY:
        pass
    elif a.what in ("cardspeed", "cardspeed-putback"):
        say("The card-speed step is NEW and has NOT RUN ON ANY CAMERA. It changes two instructions of libmpr.so (the recorder library) in the")
        say("  main application's memory: the two places that mark a card as too slow for the movie setting. Its library first checks libmpr.so's")
        say("  header and the whole card-speed check (636 bytes) against the 6.01 file; if anything is not as expected it writes nothing.")
        say("  It does not touch the open-gate or flash steps, the settings or the firmware. A cold boot (battery out for 10 seconds) returns")
        say("  the camera to stock.")
        say("While it is applied the camera lets you record any movie setting on any card it accepts. A card that is too slow fills the")
        say("  camera's buffer and the camera stops the recording with its own card-write message; the clip up to that point is normally kept.")
        say("Before you go on: a charged battery and %s." % STILL)
    elif a.what in ("ddxbase", "ddxbase-putback"):
        say("The open-gate dead/hot-pixel fix (ddxbase_fx30_v1) is OFFLINE-EMULATED ONLY and has NOT YET RUN ON A PHYSICAL FX30")
        say("  (the identical DDX BASE redirect mechanism was hardware-proven on ZV-E1 2.02 in ArcaneLantern/zve1-open-gate-test#34).")
        say("  It writes a 133-word Thumb-2 cave pair into the dead-zero .text tail of cpapp-b.bin RAM (0xb79dc0..0xb79fd4, D16) and then commits")
        say("  2 atomic 4-byte branch words at 0x723c8c and 0x825bb4 (E16) so mismatched open-gate 0x820/0x880/0x890/0x8c0/0x8d0 movie modes use")
        say("  Sony's full-sensor 0x8000 BASE defect table (factory + user Pixel Mapping) shifted for FX30's x_off % 4 == 2 slice alignment.")
        say("  A cold boot (battery out for 10 seconds) returns the camera to stock.")
        say("Before you go on: a charged battery and %s." % STILL)
    elif a.what in ("ibis-roll-lock", "ibis-roll-lock-putback"):
        say("4-Axis Anamorphic IBIS Roll Lock (ibisroll_fx30_v1): OFFLINE-EMULATED ONLY — NOT YET RUN ON PHYSICAL HARDWARE.")
        say("  Locks IBIS Roll axis compensation (5 words in cpapp-b.bin RAM) while keeping 4-axis Pitch/Yaw/X/Y stabilization active.")
        say("  A cold boot (battery out for 10 seconds) or ibis-roll-lock-putback returns the camera to stock.")
        say("Before you go on: a charged battery and %s." % STILL)
    elif a.what in ("vol-hstype", "vol-hstype-putback"):
        say("Volatile Movie-only HsTypeToIndex (VH41/VH42): OFFLINE-EMULATED ONLY — not yet tested on physical hardware.")
        say("  Patches 16 bytes in cpapp-b.bin .text (0x0046be1a..0x0046be2a) so Movie 4K uses 4 scaler units without touching 0x0155d630 (BKID 0x00030072).")
        say("  A cold boot (battery out for 10 seconds) or vol-hstype-putback returns the camera to stock.")
        say("Before you go on: a charged battery and %s." % STILL)
    elif a.what in LUTCK:
        say("LUT custom keys unlock (%s, 0x45a/0x16f): OFFLINE-EMULATED ONLY — not yet tested on physical hardware." % a.what)
        say("  8 flag bytes in appFw.so PT_LOAD[0] RX (zero code slots, Still=0). Caveat: unverified on HW whether stock User-LUT bodies use these IDs or a separate LUT key path.")
    elif a.what in AWBPRIO:
        say("FX2-style AWB priority (%s): OFFLINE-EMULATED ONLY — not yet tested on physical hardware." % a.what)
        say("  Volatile cpapp-b.bin RX LDRB.W override (0x241376 White / 0x241380 Ambience, 3 aligned 4-byte words; zero BK4/backup writes).")
        say("  awbprio = erlla-97 (-1/0/97, Erlla M10 custom tuning); awbprio-88 = fx2-stock-88 (-1/0/88, official ILME-FX2 1.01 BK4 factory values).")
        say("  No guarantee of improved white balance in every scene. A cold boot (battery out for 10 s) or putback returns to stock.")
        say("Before you go on: a charged battery and %s." % STILL)
    elif a.what in ZPD_FIX:
        say("OpenGate ZpdController SensorIF height fix (%s, opengate_zpd_fix_fx30_v1): OFFLINE-EMULATED ONLY — not yet tested on physical hardware." % a.what)
        say("  7 words (28 B) in cpapp-b.bin (0xc8b740 / 0xc8b9b0 / 0xc8bc20); fixes Still->Movie pink/black bottom band on open gate.")
        say("  A cold boot (battery out for 10 seconds) or opengate-zpd-fix-putback returns the camera to stock.")
        say("Before you go on: a charged battery and %s." % STILL)
    elif a.what in HD1080:
        say("6K->1080p oversampled HD video (%s, oversampled_1080p60_fx30_v1): OFFLINE-EMULATED ONLY — not yet tested on physical hardware." % a.what)
        say("  13 guards/writes in cpapp-b.bin (FX30 PolyEval quirk: w_off=+0x40, h_off=+0x42, NOT +0x60/+0x62).")
        say("  Incompatible with Open Gate L5/B5 (widens 0x0820). Cold boot (battery out 10 s) or oversampled-1080p60-putback returns to stock.")
        say("Before you go on: a charged battery and %s." % STILL)
    elif a.what in W24A:
        say("OPT-IN PARITY STEP (%s): OFFLINE-EMULATED ONLY — not yet tested on physical hardware." % a.what)
        if "desqueeze-photo-protect" in a.what:
            say("  Note: lcd32dsq_fx30_v1 guards overlap 0x1e2f40..0x1e2f4f / 0x1e2f80..0x1e2f8f (0 write overlap; apply lcd32dsq first if combining).")
    elif a.what in VDSQ_PROTO:
        say("Vertical desqueeze prototype (%s, fx30_vdsq_proto_v1): OFFLINE-EMULATED ONLY — not yet tested on physical hardware." % a.what)
        say("  4 B hook @ 0x1e2f10 -> 144 B cave @ 0xb79b00..0xb79b90 in cpapp-b.bin (16:9 vertical factors; swap table for 3:2 OG).")
        say("  CONFLICT: hooks 0x1e2f10 which lcd32dsq_fx30_v1 guards (0x1e2f10..0x1e2f1f) — do not stack directly.")
        say("  Cold boot (battery out 10 s) or vdsq-proto-putback returns to stock.")
        say("Before you go on: a charged battery and %s." % STILL)
    elif a.what in ("apply57-vol", "putback57-vol") or (a.k57 and not a.legacy_nvram_k16):
        say("5.7K volatile open gate (KV43/KV44): OFFLINE-EMULATED ONLY — not yet tested on physical hardware.")
        say("  Uses volatile Movie-only HsTypeToIndex instead of writing 0x0155d630 / BKID 0x00030072 (Still and S&Q HD 240 fps remain stock).")
        say("  A cold boot (battery out for 10 seconds) or putback57-vol returns the camera to stock.")
        say("Before you go on: a charged battery and %s." % STILL)
    elif a.k57 and a.legacy_nvram_k16:
        say("WARNING (--legacy-nvram-k16, fx30#31): K16 writes 0x0155d630=3 into non-volatile BKID 0x00030072 (CamShadow NVRAM),")
        say("  which survives a battery pull and breaks HD 240 fps until K17 putback is run! Prefer default volatile KV43.")
    elif a.what in ("playback", "playback-putback"):
        say("The playback step is NEW and has NOT RUN ON ANY CAMERA. It changes four instructions of av-cam.bin (the kernel's AV code) and one")
        say("  word of its decode table. Its library checks the whole code page against the firmware file, reads the processors' cache type,")
        say("  and refuses unless it can make every processor fetch the new instructions; it then writes the instructions first and the")
        say("  table word last (put back: the table word first). If anything is not as expected it writes nothing.")
    elif switching:
        say("This changes only the sensor step, from variant %s to variant %s; the other steps stay applied." % (("A", "B") if a.what == "switch-to-b" else ("B", "A")))
        say("  It has to follow an apply of this kit in the same power-on. The two variants differ in two values (first phase-detect row,")
        say("  read-out length); A is the default, B has the values of the repo's issue 1.")
    elif applying:
        if "K5" in steps:
            say("THE 5.7K STATE HAS NOT RUN ON ANY FX30. It is the A7 IV's working 5.7K state built for the FX30 and checked on the FX30's own code in")
            say("  emulation. Its sensor window is the 4K open gate's, which records on FX30s; what is new is a first-stage picture of 5760x3840, the")
            say("  output buffers for it and an encoder on both cores at about 300 Mbps. If the camera cannot do it, expect a restart or a broken")
            say("  file when MOVIE starts or when recording starts, not lasting harm: a battery pull clears it. Start from a cold boot, not from an")
            say("  applied 4K open gate.")
        else:
            say("The 4K open gate of this kit records on FX30s (NTSC and PAL, XAVC S 4K at 24p / 25p). Known limits are listed in README.md.")
    else:
        say("It has to follow an apply of this kit.")
    if a.what not in READ_ONLY:
        say("A cold boot (battery out for 10 seconds) returns the camera to stock. On the A7S III the power switch did too:")
        say("so KEEP THE CAMERA SWITCHED ON from now until the script says it is finished.")
    if a.what in INDEPENDENT:
        pass
    elif a.what in ("playback", "playback-putback"):
        say("Before you go on: a charged battery, %s, and the camera NOT in playback (no clip open)." % STILL)
    elif a.what == "apply":
        say("Before you go on: File Format already set to XAVC S 4K at 24p (25p on a PAL camera), %s, a charged battery," % STILL)
        say("and a camera that was cold booted and has not been in Movie or S&Q since. (If it starts in Movie: choose a still mode,")
        say("pull the battery for 10 seconds, put it back and switch on: it starts in the still mode.) If kit v1 is still applied: cold boot first.")
        say("(If the open-gate state is already applied in this power-on, its steps will say NOTHING TO DO: that is fine.)")
    else:
        say("Before you go on: a charged battery, and %s." % STILL)
    if input("Firmware version in the camera's menu: ").strip() != FIRMWARE:
        raise SystemExit("Not %s. Nothing was sent." % FIRMWARE)
    if a.what not in READ_ONLY and input("Type YES to write to the camera's memory: ").strip() != "YES":
        raise SystemExit("Not confirmed. Nothing was sent.")
    if one:
        one_session_apply(a.what, plan, FIRMWARE, applying, identity)
    for n, k in enumerate(steps if not one else (), 1):
        if not wait_for_drive(n == 1):
            raise SystemExit("The camera did not show up as a USB drive. Stopped before step %d (%s)." % (n, k))
        say()
        say("=" * 78)
        say("Step %d of %d: %s, %s" % (n, len(steps), k, fx30_run.WRITE_STEPS[k][2]))
        cmd = [sys.executable, "-I", "-B", str(RUNNER), k, "--go", "--writes-memory", "--firmware-shown", FIRMWARE]
        clear = last_result_sha()
        if clear:
            cmd += ["--clear-result", clear]
        rc = subprocess.run(cmd).returncode
        which, f = step_outcome()
        for other in (OTHER_PUTBACK.get(k, ()) if a.what == "putback" else ()):
            if rc or which != k or not f or f.get("outcome") != "NOTHING WRITTEN":
                break
            # the camera holds another variant or the other state: this put back wrote nothing (it writes only over its own bytes); run the next one
            say()
            say("%s wrote nothing: the camera does not hold its bytes. Running the put back of the other variant or state (%s)." % (k, other))
            if not wait_for_drive(False):
                raise SystemExit("The camera did not show up as a USB drive. Stopped before %s." % other)
            cmd = [sys.executable, "-I", "-B", str(RUNNER), other, "--go", "--writes-memory", "--firmware-shown", FIRMWARE]
            clear = last_result_sha()
            if clear:
                cmd += ["--clear-result", clear]
            rc = subprocess.run(cmd).returncode
            which, f = step_outcome()
            k = other
        if rc or which != k or not f or not f.get("ok"):
            say()
            say("STOPPED at step %d (%s): %s" % (n, k, "the session did not finish" if rc or which != k or not f else "outcome " + f["outcome"]))
            say("Steps before it are %s. To be sure of the camera's state: cold boot it (battery out for 10 seconds)." % ("applied" if applying else "put back"))
            say("Please send the newest folders in camera_private.")
            raise SystemExit(1)
    say()
    say("All %d steps passed (%s)." % (len(steps), a.what))
    if a.what == "flash-check":
        which, f = step_outcome()                    # in one session the newest result is the last step's: F18's
        say("The external-flash step's sites: %s." % (f or {}).get("outcome", "not read"))
        for ln in (f or {}).get("flash_lines", []):
            if not ln.startswith("instance bytes"):
                say("  " + ln.strip())
        say("Please send the newest folder in camera_private with your report (it holds the whole result, with the shoe object's first bytes).")
    elif a.what == "flash":
        say("The external-flash step is in the camera's memory. Now, in this order (and write down what each does):")
        say("  1. Unplug USB.")
        say("  2. Turn the MODE dial / press MODE: choose Movie, wait two seconds, then choose Manual Exposure (M) again. The camera only")
        say("     re-checks the shutter type when it leaves the still modes; without this Flash Mode stays greyed out.")
        say("  3. Fit a Sony flash on the shoe (a Multi Interface flash such as an HVL-F28RM/F46RM/F60RM) and switch it on; if it was already")
        say("     on, switch it off and on again. Set the FLASH to MANUAL power, low (1/16 or 1/32).")
        say("  4. MENU > Exposure/Color > Flash > Flash Mode: choose Fill-flash. Is the Flash menu there at all, and is Flash Mode greyed out?")
        say("  5. Shutter 1/8 s (not faster), ISO 400 or less, lens cap off, a wall or a card at 1-2 m. Take one still.")
        say("     Did the flash fire? Is the frame lit evenly, lit only in a band, or not lit?")
        say("  6. Then 1/15 s and 1/30 s, one still each: where does a dark band appear? (expected near 1/15 s or 1/30 s: the sensor's read-out)")
        say("  7. Plug USB in again (a still mode) and run flash_check once, with the flash on the camera and switched on.")
        say("Do not use TTL, wireless or high-speed sync for this test. If the camera stops or freezes: battery out for 10 seconds (that also")
        say("returns it to stock). To return to stock without that: flash_putback, then Movie and back to a still mode.")
    elif a.what == "flash-putback":
        say("The external-flash step is put back. The flash ban returns at the next switch to Movie and back to a still mode (or a cold boot).")
    elif a.what == "cardspeed-check":
        which, f = step_outcome()                    # in one session: V18's
        say("The card-speed step's sites: %s (READY = stock, the card speed is checked; APPLIED = it is not)." % (f or {}).get("outcome", "not read"))
        for ln in (f or {}).get("flash_lines", []):
            say("  " + ln.strip())
        say("Please send the newest folder in camera_private with your report.")
    elif a.what == "cardspeed":
        say("The card-speed check is off in the camera's memory. Now, in this order (and write down what each does):")
        say("  1. Unplug USB. Set Movie, then File Format XAVC S-I 4K (or the setting your card was refused for).")
        say("  2. The camera works out a slot's 'card fast enough' state when a card is mounted or a movie setting changes. So take the card")
        say("     out and put it back (or change File Format to something else and back) once now, with the step applied.")
        say("  3. Is the 'cannot record with this card' / V90 message gone? Record 30 seconds, then a few minutes.")
        say("     Does the recording run to the end, or does the camera stop it (and with which message)?")
        say("  4. Check the clip on a computer (plays to the end, no dropped frames).")
        say("  5. Plug USB in again (a still mode) and run cardspeed_check once.")
        say("Tell us the card or drive (make, model; for an NVMe adapter both the adapter and the drive), the file format and frame rate.")
        say("To return to stock: cardspeed_putback, or battery out for 10 seconds.")
    elif a.what == "cardspeed-putback":
        say("The card-speed step is put back: the camera checks the card's speed again at the next card mount or movie-setting change.")
    elif a.what == "ddxbase-check":
        which, f = step_outcome()
        say("ddxbase_fx30_v1 sites: %s (READY = stock, APPLIED = active, NOT READY = partial or foreign)." % (f or {}).get("outcome", "not read"))
    elif a.what == "ddxbase":
        say("ddxbase_fx30_v1 is applied in coprocessor RAM (OFFLINE-EMULATED ONLY; NOT YET RUN ON A PHYSICAL FX30).")
        say("  Unplug USB, switch to Movie (or re-enter Movie if already there) so DDX reloads from the full-sensor 0x8000 BASE list.")
        say("  To return to stock: ddxbase-putback (E17 then D17), or a cold boot (battery out for 10 seconds).")
    elif a.what == "ddxbase-putback":
        say("ddxbase_fx30_v1 is put back to stock (atomic commit word restored first, then cave zeroed).")
    elif a.what == "ibis-roll-lock":
        say("ibisroll_fx30_v1 is applied in coprocessor RAM (OFFLINE-EMULATED ONLY — NOT YET RUN ON PHYSICAL HARDWARE).")
        say("  Roll IBIS is locked to 0 while Pitch/Yaw/X/Y remain active. To return to stock: ibis-roll-lock-putback (I17), or battery out for 10 seconds.")
    elif a.what == "ibis-roll-lock-putback":
        say("ibisroll_fx30_v1 is put back to stock (5-axis IBIS restored).")
    if "K5" in steps:
        say("THE 5.7K STATE IS APPLIED (not yet run on any FX30; please report exactly what happens).")
        say("  Expected: XAVC S 4K at 24p (25p on a PAL camera) records a 5760x3840 file; on the 100M record settings at about 300 Mbps, with")
        say("  I and P pictures only. Use a fast card (V90 or CFexpress Type A): 300 Mbps is 37 MB a second, and the camera's own card check")
        say("  goes by the menu's record setting, not by the real rate.")
        say("  SteadyShot: Off or Standard, not Active (Active asks for a larger picture than the 5.7K records hold).")
        say("  Do not play 5.7K clips back on the camera (they do not play on the A7 IV either). Check them on a computer.")
        say("  If the camera stops, restarts or records a broken file: set a still mode, replug USB and run dump_info_57, then send camera_private.")
    if "B5" in steps:
        say("The sensor step is VARIANT B (first phase-detect row 145, read-out length 2020). Please say so in your report.")
    elif switching:
        say("The sensor step is variant A again (the default: first phase-detect row 121, read-out length 2014).")
    if applying and a.what == "apply":
        if a.no_meta:
            say("The files' MP4 headers say 3840x2160 (--no-meta): editors may open them squeezed; a remux to 3840x2560 fixes that.")
        else:
            say("The files' MP4 headers (tkhd, stsd, Sony's PROF) now say 3840x2560: editors should open them at 3:2 without a remux.")
            say("  Sony's XML (in the file and the sidecar) still says 3840x2160, 16:9.")
        say("DO NOT PLAY CLIPS BACK ON THE CAMERA while it is applied: the FX30 opens playback at 4096x2160 like the FX3, where an open-gate")
        say("  clip showed 'unable to display' and a second try froze the camera until the battery was pulled. Check the clips on a computer.")
        say("  (The optional, untested playback step is meant to fix this: fx30_apply.py playback / playback_fix_apply.)")
    if with_screen and a.what in ("apply", "screen"):
        say("The screen step: in Movie the rear screen should now show the whole picture at 3:2. The FX30's rear screen is 4:3 (panel type 2,")
        say("  read on three cameras), so there are thin black bars above and below. A circle should look round.")
        say("  De-Squeeze Display (MENU > Setup > Display Option > De-Squeeze Display) now de-squeezes the 3:2 picture:")
        say("  1.3x shows 1.95:1, 1.5x 2.25:1, 1.6x 2.475:1, 2.0x 3:1 (the whole frame; the stock centre crop is off). The file does not change.")
        say("  While it is applied every 16:9 picture is shown as if it were this 3:2 picture (other movie formats look wrong on the screen).")
        say("  Please report: the screen with De-Squeeze Display Off and at each factor (a photo of something round helps), and the focus frames.")
    if a.what == "playback":
        say("The camera's playback decoder now opens the A7 IV's 7690x4320 channel (the one the A7 IV plays 3840x2560 clips with).")
        say("Please test, in this order, and write down what each does:")
        say("  1. Unplug USB. Press the playback button and open an ordinary clip (16:9, e.g. 4K or HD, recorded without the open-gate state).")
        say("  2. Then ONE open-gate 3840x2560 clip. If it says 'Unable to display': do NOT try again (a retry froze an FX3 before);")
        say("     leave playback and report. If the camera freezes or restarts: pull the battery for 10 seconds.")
        say("  3. If it plays: does it show the whole 3:2 frame, and does it play to the end?")
        say("Then send the newest folders in camera_private. To put it back: playback-putback, or battery out for 10 seconds.")
    elif a.what == "playback-putback":
        say("The playback decoder is stock again (4096x2160).")
    if closing:
        if not movie:
            say(">>> BEFORE you unplug: set %s. Then unplug USB." % MOVIE)
        else:
            movie_session("dump57" if "K5" in steps else "dump")
        say()
        say("Record in XAVC S 4K at 24p (23.98p), or 25p on a PAL camera. XAVC HS 4K: testers report that its 4:2:2 10-bit settings restart the")
        say("  camera when recording starts (the patch is gone after the restart); 4:2:0 recorded for some. Use XAVC S unless you are testing HS.")
        say("  Power: switching the camera off for more than about ten seconds removes the image processor's part and keeps the encoder's part,")
        say("  which gives a 16:9 picture in a taller file. After any power-off, pull the battery for ten seconds and apply again.")
        say("  30p (and 24.00p on a PAL camera) read the tall window too, but their encoder is not set up: do not record them.")
        say("  Do not use 60p, 120p, S&Q or Proxy Recording.")
        say("If the rear screen first shows a 16:9 layout with a bar at the bottom: open and close MENU once (seen under kit v1).")
        if "B5" not in steps:
            say("A/B test: if the picture fills the frame but its colours are wrong, set a still mode and run open_gate_switch_to_b (the sensor")
            say("  step's variant B: two values differ), record again and report both. If the picture does not fill the frame, B will not help.")
        say("If the camera stops or restarts: do NOT pull the battery yet. Choose a still mode, replug USB and run dump_info, then send camera_private.")
        say("To return to stock: battery out for 10 seconds.")


if __name__ == "__main__":
    main()
