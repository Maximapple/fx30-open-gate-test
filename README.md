# FX30 open gate: test kit (firmware 6.01)

<p><b>The 4K open gate of this kit (v2) records on FX30s. New on 2026-11-28: a 5.7K state (5760 × 3840, about 300 Mbps, no B frames), which has not run on any camera yet.</b> Kit v1 did not work: the cause was found and fixed in v2 (see "What v1 got wrong"). The kit brings the open gate that works on the A7 IV, A7S III and FX3 to the Sony FX30 (ILME-FX30) firmware 6.01. It is meant to record a true 3840 × 2560 picture of the 3:2 area of the FX30's 6K read-out, in XAVC S 4K and XAVC HS 4K at 23.98p (25p on a PAL camera), with MP4 headers that say 3840 × 2560. It also shows the whole picture at 3:2 on the rear screen and sets the FX30's own De-Squeeze Display for it. The patch only writes to the camera's memory: a battery pull removes it.</p>

**What testers have reported with v2** (the repo's issues, 2026-11-26/27; NTSC and PAL, firmware 6.01, default sensor variant A):

- **XAVC S 4K at 23.98p and 25p records the whole 3840 × 2560 picture** with right colours and levels; the closing dump says the sensor is programmed for 3968 rows from row 94 and AGREE. Nobody needed variant B.
- **XAVC HS 4K:** the 4:2:2 10-bit settings restart the camera when recording starts (the patch is gone afterwards). 4:2:0 recorded for some testers. Cause not found yet.
- **The power switch** removes the image processor's part of the patch after about ten seconds off but leaves the encoder's part: the result is a 16:9 picture in a taller file. After any power-off, pull the battery for ten seconds and apply again.
- **Autofocus** works in the 16:9 middle; one tester found that the top and bottom strips of the 3:2 frame are not focus areas, and the grid lines cover only the 16:9 area.
- One tester saw stuck pixels; whether they are there without the patch is not settled.
- **New, optional, offline-emulated only (NOT yet run on a physical FX30): open-gate dead/hot-pixel fix (`ddxbase_fx30_v1`).** In open gate (`5952 × 3968` from row `94`, first-stage `rect_h = 3976`), stock 16:9 `0x0820`/`0x0880`/`0x0890`/`0x08c0`/`0x08d0` Backup defect-pixel entries (`rect_h = 3356`, `y_off = 406`) mismatch and misplace defect coordinates (Left shifted up 406 rows and left 134 px; Right drops out 100%). Because FX30 open-gate slice X origins are `134` (`33*4 + 2`) and `2782` (`695*4 + 2`), redirecting to `0x8000` BASE alone still misses by 2 pixels horizontally on the 4-pixel-granular hardware origin register. `ddxbase` (`E15` read-only check, `D16` 133-word cave pair in the dead-zero `.text` tail `0xb79dc0..0xb79fd4`, `E16` 2 atomic 4-byte commit words at `0x723c8c` and `0x825bb4`) redirects mismatched open-gate movie modes to Sony's own full-sensor `0x8000` BASE defect table (factory + user Pixel Mapping) and shifts SRAM entries by `-(x_off & 3)` while stock 16:9 modes pass through untouched. Run standalone (`ddxbase_check` / `ddxbase_apply` / `ddxbase_putback`, or `fx30_apply.py ddxbase-check` / `ddxbase` / `ddxbase-putback`) or opt in via `--ddxbase`. The identical DDX BASE redirect mechanism was hardware-proven on ZV-E1 2.02 (`ArcaneLantern/zve1-open-gate-test#34`); this FX30 6.01 port is offline-emulated only (ARM32 Thumb-2 `cpapp-b.bin` + AArch64 helper ELFs in Unicorn) and has not yet been run on a physical FX30.
- Firmware 6.00 is refused by the check (it is a different build). A contributor runs rebuilt steps on 6.00; that is not part of this kit.

**What v1 got wrong.** On three cameras (NTSC and PAL) every step applied, the camera kept working and the file was 3840 × 2560, but:

- the picture filled only the top 2160 of the 2560 rows, with black below;
- the colours shifted, mostly towards blue, and dark levels were crushed.

The cause, read from a tester's dump and confirmed in the firmware: the FX30 sets the sensor window in **two** places. One is the set of tables and records that tell the image processor what the sensor sends; v1 changed those. The other is seven registers of the sensor itself, which v1 did not change, because I had read the table that holds them (the "register matrix") from the wrong start and missed its first 15 rows. So the sensor kept sending 3348 rows while everything after it expected 3968. That gives exactly the black band (3348 of 3968 rows = 2160 of 2560), and the colour fault follows from the lead-in rows, phase-detect rows and black reference being read in the wrong places.

**What v2 changes.**

- **The sensor's seven window registers are written too** (first row, number of line pairs, the phase-detect rows, the lead-in).
- **The window starts at row 94, not 96.** Every stock window of this sensor mode starts at a row that is 2 more than a multiple of 4; v2 keeps that.
- **The debug dump now reads what the sensor is programmed for** and says plainly whether it agrees with the records. v1's dump could not show this fault.
- **A second sensor variant, B, for an A/B test** (see "Variant B"): the same design with the two values another tester reported clean colour with. A is the default.
- A program file left on the camera by a cut-off session (of v1 or v2) is removed automatically at the next run.
- Harmless lines (`read failed -21`, `truncated at 2048 bytes`) no longer count as problems.

**Where it stands:**

- **Built and emulated; v2 not run.** Every step is built from the FX30 6.01 firmware's own tables and checked against the FX30's own code in emulation. New for v2: the firmware's own routine that sends the sensor its registers was run in emulation with the new values, and the tester's real v1 dumps were replayed through the new dump reader, which flags v1's fault on them (`PORT_NOTES.md`).
- **How it works on the FX30.** In 4K the FX30 reads a 5952 × 3348 window of its sensor ("6K") and scales it to 4K. The kit keeps the 4K mode's own sensor mode and line timing and only makes the window taller, in the sensor's registers and in the tables that describe it:

  | | Stock 4K | This kit |
  |---|---|---|
  | Sensor window | 5952 × 3348 (16:9) from row 406 | **5952 × 3968 (3:2) from row 94** |
  | Share of the sensor (6192 × 4128) | 96% × 81% | **96% × 96%** |
  | Line pairs the sensor reads per frame | 1,680 | 1,990 (of 4,410 line periods in a 24p frame) |
  | File | 3840 × 2160 | **3840 × 2560** |

  The taller picture is squeezed into the stock first-stage picture and stretched back to 3:2 at the end, the A7 IV's proven method (on the FX30 the scaler's own code was emulated with it and keeps every row).
- **The shape of the kit is the FX3 kit's** (`fx3-open-gate-test`, which records open gate on two FX3s): the same launchers, the read-only check before any write, the closing read-only session, Windows, macOS and Android. Its encoder, MP4-header, screen and playback steps are the FX3 kit's at the FX30's addresses (the FX30's main-processor software is the FX3's, moved). No raw-write-buffer step is needed: the FX30's stock buffer already holds the taller picture.

**Kits cannot be mixed up.** The FX3, FX2, ZV-E1 and A7S III kits' check libraries say NOT READY on an FX30, and their write steps write nothing on one. This kit's check says NOT READY on an FX3, FX2 or A7 IV. Every write step writes nothing unless each byte it changes holds exactly the FX30 6.01 stock value. All of this was checked in emulation.

| Launcher | What it does | Writes to the camera? |
|---|---|---|
| `check_readonly.cmd` | Confirms the camera runs the 6.01 software the port was made from and reads what every patch site holds. Verdict READY / NOT READY | No |
| `dump_info.cmd` | **The debug dump for testers.** The same as the check, plus: memory map, the camera's own logs (kernel and image processor), **the window the sensor is programmed for and whether it agrees with the stored mode records**, the scaler's state, the display (panel type, 3:2 ratio, frame tables, de-squeeze words) | No |
| `open_gate_apply.cmd` | Applies open gate in four steps: sensor, output size, encoder (with the MP4 headers), then the rear screen at 3:2 with De-Squeeze Display set for it. Ends with one read-only dump | **Yes: memory only** |
| `open_gate_apply_no_screen.cmd` | Only the three open-gate steps | **Yes: memory only** |
| `open_gate_apply_no_meta.cmd` | Open gate with the encoder step that leaves the MP4 headers at 3840 × 2160 | **Yes: memory only** |
| `open_gate_apply_variant_b.cmd` | **A/B test:** the apply with the sensor step's variant B. Only if the default gives a full picture with wrong colour | **Yes: memory only** |
| `open_gate_switch_to_b.cmd` | **A/B test:** after a normal apply in the same power-on, changes only the sensor step to variant B | **Yes: memory only** |
| `open_gate_switch_to_a.cmd` | **A/B test:** changes the sensor step back from variant B to the default | **Yes: memory only** |
| `open_gate_apply_57.cmd` | **5.7K, NOT RUN ON ANY FX30:** a real 5760 × 3840 file, about 300 Mbps on the 100M record settings, no B frames, MP4 headers at 5760 × 3840 (see "5.7K") | **Yes: memory only** |
| `open_gate_apply_57_no_meta.cmd` | 5.7K with the MP4 headers left at 3840 × 2160 | **Yes: memory only** |
| `open_gate_putback_57.cmd` | Puts the four 5.7K steps back | Yes: memory only |
| `dump_info_57.cmd` | The debug dump for a camera in the 5.7K state (the ordinary dump calls that state NOT READY) | No |
| `open_gate_putback.cmd` | Puts the four steps back (it finds which sensor variant or state is in memory) | Yes: memory only |
| `screen_putback.cmd` | Puts the screen step back | Yes: memory only |
| `playback_fix_apply.cmd` | **Optional, not run on any camera** (the FX3's own was not run either): lets the camera play 3840 × 2560 clips back (see "While it is applied") | **Yes: memory only** |
| `playback_fix_putback.cmd` | Puts the playback step back | Yes: memory only |
| `flash_check.cmd` | **New, external-flash test:** reads what the flash step's 17 places hold now and the state of the camera's shoe table (see "External flash with the electronic shutter") | No |
| `flash_apply.cmd` | **New, not run on any camera:** lets the FX30 use a Sony shoe flash with its electronic shutter. Independent of open gate | **Yes: memory only** |
| `flash_putback.cmd` | Puts the flash step back | Yes: memory only |
| `cardspeed_check.cmd` | **New, card-speed step:** says whether the camera's card-speed check is stock or off (see "No card-speed check") | No |
| `cardspeed_apply.cmd` | **New, not run on any camera:** turns off the card-speed check (V90 for XAVC S-I, V60 for 200 Mbps ...), e.g. for an NVMe drive in a CFexpress Type A adapter. Independent of open gate | **Yes: memory only** |
| `cardspeed_putback.cmd` | Puts the card-speed step back | Yes: memory only |
| `ddxbase_check.cmd` | **Optional, read-only:** checks all 6 guards, 133 cave words and 2 commit words of `ddxbase_fx30_v1` (`E15`) | No |
| `ddxbase_apply.cmd` | **Optional, offline-emulated only (NOT yet run on a physical FX30):** open-gate dead/hot-pixel fix (`ddxbase_fx30_v1`: `E15` check, `D16` caves, `E16` atomic commit words). Can also be combined via `--ddxbase` | **Yes: memory only** |
| `ddxbase_putback.cmd` | Puts `ddxbase_fx30_v1` back (`E17` commit words first, then `D17` caves zeroed) | Yes: memory only |
| `ibis_roll_lock_apply.cmd` | **Optional (`OFFLINE-EMULATED ONLY — NOT YET RUN ON PHYSICAL HARDWARE`):** 4-Axis Anamorphic IBIS Roll Lock (`ibisroll_fx30_v1`: `I16`, keeps Pitch/Yaw/X/Y active). Can also be combined via `--ibis-roll-lock` | **Yes: memory only** |
| `ibis_roll_lock_putback.cmd` | Puts `ibisroll_fx30_v1` back to stock 5-axis IBIS (`I17`) (`OFFLINE-EMULATED ONLY — NOT YET RUN ON PHYSICAL HARDWARE`) | Yes: memory only |

Nothing in this kit writes to the camera's firmware or to its settings.

## One USB connection, and the desktop window (2026-11-29, not run on an FX30 yet)

- **One connection for the whole run.** Every write launcher now sends all its steps in **one** USB connection: plug in once and leave the cable in until the script says it is finished. The script starts with this kit's read-only check (the same program `check_readonly` runs) in that connection and writes nothing unless it says VERDICT READY, so a separate `check_readonly` run first is no longer needed. Each step is still the same pinned program, checked the same way, and the run stops at the first step that does not end in DONE or NOTHING TO DO. This way of running has worked on an A7 IV and an FX2; **it has not run on an FX30 yet**. If a run stops at its second step saying the camera may not take a second program in one session, cold boot and run it again with `--replug` added (the old way: one connection per step, with an unplug and replug between, after a saved READY check).
- **The closing read-only session is now optional**: add `--movie-check` (or tick the box in the window or the app) to have it after an apply. Without it the script says what to do instead.
- **`open_gate_putback` stays one connection per step** (with an unplug and replug between): which put back runs next depends on what the camera answers. The flash and card-speed steps start with the same read-only check, which must show the 6.01 software.
- **The desktop window**: `windows/open_gate_window.cmd`, `macos/open_gate_window.command` open a window with every write launcher as a button, the boxes *Replug between steps* and *Movie check after apply*, the extra options, Self-test and Dry run. It runs the same script as the launchers and asks its questions in dialogs; on macOS it asks for your password once per run. It needs a Python with Tk (python.org's installer has it). Not run with a camera yet; more in `desktop/README.md`.
- **Android app 0.7**: the same one connection; a *Replug between steps* box and a *Movie check after apply* box.

## Before you start

1. The camera's menu must show **Ver. 6.01**. On any other version, stop and tell us the version.
2. **USB Connection Mode: Mass Storage.**
3. A charged battery. Do not record or play back while a step runs.
4. **Modes.** The FX30 has no mode dial: press **MODE**, turn the control wheel to the mode, press its centre. Below, "STILL" means a still-image mode (Program Auto, Aperture or Shutter Priority, Manual Exposure) and "MOVIE" means Movie.

## Windows, once

1. Install Python 3.10 or later from python.org (with the "py launcher").
2. Run `windows/setup.cmd`.
3. Install the libusb-win32 driver for the camera with [Zadig](https://zadig.akeo.ie): Options, List All Devices, pick the camera, choose libusb-win32, Replace Driver. The first run switches the camera to service mode, where it shows up as a new device (054C:0336 on the other bodies): install the driver for that one too, then run the step again.

## macOS, once (not run with an FX30 yet)

The macOS kit is the A7 IV kit's macOS port, carried over unchanged apart from the launcher names. It runs the same scripts as Windows (`windows/tools`).

1. Python 3.9 or later: the one macOS offers with the Xcode Command Line Tools (run `xcode-select --install` in Terminal) works, or install it from python.org.
2. Double-click `macos/setup.command`. It sets up Python and the USB library the scripts use. No Homebrew and no driver are needed.
3. Each Windows launcher has a macOS twin with the same name (`macos/check_readonly.command`, `dump_info.command`, `open_gate_apply.command`, and so on). Everything below that says `.cmd` works the same with the `.command` file.

Each live run asks for your Mac password: macOS keeps its own driver on the camera's USB connection, and only an administrator can hand the camera over to the script. The script unmounts the camera's memory card first; it does not erase anything on it. The results go to the same `windows/camera_private` folder.

If macOS refuses to open a .command file ("unidentified developer" or "could not verify"), open System Settings > Privacy & Security, scroll down and click "Open Anyway". Or open Terminal, type `bash` and a space, drag the .command file into the window, and press Return.

## Android (app 0.6)

**App 0.9 (2026-11-29): USB fix.** The app now sends every USB write to the camera in pieces of 16 KB, as a PC does. Before, a phone often failed to send the larger programs (about 50 KB) in one go: the run stopped with "The write got no answer" and the camera dropped off USB (seen on an A7S III tester's phone). The camera receives exactly the same data, and the kit's files are unchanged. Not run on a phone yet.

**App 0.8 (2026-11-29): new screen.** It scrolls at any text size, with *Setup* and *Log* tabs; *Self-test*, *Dry run*, *USB devices* and *Export logs* are under *Tools*; a run shows its last line, whether the camera is on USB and then the result in a bar at the bottom, and *Share zip* sends the exported logs from the phone. The buttons run the same steps as before.

`android/FX30-OpenGate.apk` runs this kit from a phone connected to the camera by USB-C (or an OTG adapter). It carries exactly the files in `windows/tools` of this commit and runs them unchanged; only the USB access, the dialogs and the folder for the results are the phone's.

1. Install the APK (allow installing from unknown sources). It installs beside the other kits' apps; they do not share anything on the phone.
2. Set the camera as for the PC (below), and also **USB Power Supply: Off**, or it charges from the phone.
3. **Apply to camera** starts with the read-only check in the same connection (app 0.7): nothing is written unless it says READY. **Read-only check** on its own still works; **Put back** still runs one connection per step. The "Screen step" box chooses between the four-step apply (ticked) and the three open-gate steps only. Leave the "Sensor variant B" box unticked unless you are doing the A/B test below; **Put back** works for either variant. The **5.7K** box (new in 0.6, not run on any camera) makes Apply, Put back and Dump info use the 5.7K state; read "5.7K" below first. **Dump info** is the debug dump.
4. When Android asks to open *FX30 Open Gate* for the camera, tick **Always** and press OK. It comes up twice: once in Mass Storage, once in service mode.
5. When the log says **unplug and plug in again** (Put back, or *Replug between steps* ticked), do that with the phone cable. Otherwise leave the cable in until the log says the run is finished. Never switch the camera off.
6. **Stop waiting** ends a wait for the camera. It never interrupts a step that is talking to the camera.
7. Afterwards, **Export logs** writes a zip to `Download/FX30-OpenGate/` on the phone: send that zip back.

**Self-test** and **Dry run** need no camera and send nothing. The row **Flash check (read-only) / Flash test (untested) / Flash put back** runs the external-flash test below. The row **Card speed check (read-only) / Card speed check off (untested) / Card speed put back** runs the card-speed step below.

## The read-only steps (check and debug dump)

Each launcher asks for the firmware version the menu shows. Each run makes a new folder in `windows/camera_private`: the report (`fx30_report.txt`), the raw result, and for a dump the coprocessor pages it copied (`cp_*.bin`).

- **Check or dump in the stills state:** set STILL, connect, run the launcher.
- **Dump of the 4K state:** set File Format XAVC S 4K (or XAVC HS 4K) at 24p, S&Q off. Set MOVIE, record a few seconds, stop. **Stay in MOVIE**, connect, run `dump_info.cmd`.

What they do to the camera: they switch it to service mode, write one small program file to the service partition, which the camera loads once, and delete that file again in the same session. The program only reads and creates one file, its report, on the camera's RAM disk. Its source is `windows/tools/camera_tests/CT6_memory_read_check/helper_fx30/fx30read.c`.

## The write steps

**What they change.** Four groups of bytes in the running camera's memory, one per step:

1. **Sensor** (`ogsq_fx30_v2`): in the five 4K 16:9 drive modes (24p, 25p, 30p, each also in its longer-line variant), the sensor window 5952 × 3968 from row 94 instead of 5952 × 3348 from row 406:
   - **seven sensor registers** in the register matrix (new in v2): first row, line pairs, first phase-detect block, phase-detect rows, lead-in;
   - 9 table cells per mode that describe the same window to the image processor;
   - the two 4K picture records (first stage 5976 × 3976, squeezed into the stock 4336 × 2438 picture);
   - 24 bytes of each mode's stored record, with the vertical ratio 27/32 that makes the scaler keep every row. The camera computes those records at start-up from its NTSC or PAL table; the step finds which and writes the matching values. The table and register values are the same on NTSC and PAL cameras.

   The sensor gets its registers when the camera sets the movie mode, so enter MOVIE after the apply, not before.
2. **Output size** (one word): 3840 × 2160 becomes 3840 × 2560.
3. **Encoder** (101 + 6 sites): the encoder's tables for XAVC HS 4K and XAVC S 4K at 23.98p and 25p, and the two height values the MP4 writer puts in the file's headers, 2160 → 2560. `open_gate_apply_no_meta.cmd` leaves the headers at 2160.
4. **Screen** (30 words):
   - a 16:9 live view is shown at the 3:2 shape (it holds the whole 3:2 picture squeezed);
   - the focus and tracking frames are told where the picture now is;
   - De-Squeeze Display's shapes are set for the 3:2 picture (below).

Each step first checks that every byte it is about to change holds its stock value, writes, reads back, and undoes its own writes if anything does not match. `open_gate_apply_no_screen.cmd` runs only the first three.

**De-Squeeze Display** (Sony's own feature, MENU > Setup > Display Option > De-Squeeze Display). The camera works out each shape for a 16:9 picture. With the open-gate picture, which is 3:2, every shape would be about 18% off, so step 4 gives it the shapes of the 3:2 frame:

| Setting | Stock FX30, 16:9 picture | With this kit, the 3:2 open-gate picture |
|---|---|---|
| 1.3x | 2.31:1 | **1.95:1** |
| 1.5x | 2.67:1 | **2.25:1** |
| 1.6x | 2.93:1 | **2.475:1** |
| 2.0x | 2.67:1 (the centre 4:3 of the frame) | **3:1: the whole frame** (the centre crop is turned off) |

It changes only the preview, not the recorded file.

**What we do not know yet.**

- **Whether the sensor accepts the taller window.** v1 never asked it (its registers stayed stock), so this is still the first real test. No stock FX30 movie mode reads more than 1,680 line pairs at this speed; the full height is read only by the stills modes, at a slower line rate. The register values follow rules that all four stock windows of this sensor mode obey, read from the firmware (`PORT_NOTES.md`). If the sensor or its link refuses, expect a broken picture or a restart when MOVIE starts, not lasting harm: a battery pull clears it.
- **Whether the colour is right once sensor and picture side agree.** I expect so, because the mismatch that caused it is removed, but only a camera can show it.
- **The phase-detect rows** (autofocus). The window carries 82 rows of phase-detect data instead of 68. If the count is wrong, autofocus may misbehave or the picture may break.
- **XAVC HS.** Under v1 one camera restarted when File Format was changed to XAVC HS with the patch applied. The cause is not known. Test XAVC S first.
- **The power switch.** On the A7 IV switching off and on keeps the patch; on the A7S III it removes it. Not known on the FX30: keep it switched on during the apply.
- **The rear panel** is 4:3 (type 2, read on three cameras; 2,359,296 dots = 1024 × 768), so the 3:2 picture has thin black bars above and below.
- **Exposure, autofocus, rolling shutter, long recordings, heat:** the sensor reads 18.5% more rows per frame, so rolling shutter grows by about the same.

**While it is applied**

- Record **XAVC S 4K at 24p (23.98p), or 25p on a PAL camera** first. Try **XAVC HS 4K** only after an XAVC S clip is good, and tell us what it does. 30p (and 24.00p on a PAL camera) read the tall window too, but their encoder is not set up: do not record them. 60p, 120p, S&Q, HD formats and Proxy Recording are not set up and are likely to fail.
- On the rear screen every 16:9 picture takes the 3:2 shape, and De-Squeeze Display uses the 3:2 shapes, so other movie formats look wrong there. HDMI output is not part of this kit and has not been checked.
- **Do not play clips back on the camera.** Like the FX3, the FX30 opens every movie playback at 4096 × 2160; on two FX3s an open-gate clip showed "Unable to display" and a second try froze the camera until the battery was pulled. Check the clips on a computer. The optional playback step (`playback_fix_apply.cmd`, below) is meant to fix this and has not run on any camera.

**How to run it**

If kit v1 is still applied, pull the battery for 10 seconds first.

1. In the menu, set File Format **XAVC S 4K** and 24p (25p on a PAL camera). S&Q off. De-Squeeze Display Off for now. Proxy Recording Off.
2. **A stock baseline (new, one minute):** set MOVIE, record a few seconds, stop, stay in MOVIE, connect USB and run `windows/dump_info.cmd`. This shows the stock sensor state in movie mode, which v1's dumps did not capture.
3. Set STILL. Then pull the battery for 10 seconds and switch on, so that nothing of an earlier run is left. Do not go to MOVIE yet.
4. Connect USB. (`windows/check_readonly.cmd` first is no longer needed: the apply starts with the same check.)
5. Run `windows/open_gate_apply.cmd` (or the window). It asks for the firmware version and for a typed YES.
6. It runs the read-only check and four steps in **one USB connection**: leave the cable in. **Do not switch the camera off and do not pull the battery** until the script says it is finished.
7. With `--movie-check` (or the window's box), after the four steps the script asks for one more session, which only reads. **Unplug USB, set MOVIE, look at the screen for five seconds, and plug in again.** The script then runs the debug dump by itself and prints:
   - the window the stored record describes (expected: 3968 rows from row 94);
   - the window the **sensor** is programmed for (expected: the same), and **AGREE** or **DO NOT AGREE**;
   - the rear panel's type.

   If it says DO NOT AGREE, send the folder and stop there: recordings will not be right.
8. When it says so, unplug. The rear screen should show the whole picture at 3:2. If it first shows a 16:9 layout with a bar at the bottom, open and close MENU once (seen under v1).
9. Record 10 to 30 seconds in XAVC S 4K and stop. Set MOVIE again if needed, connect USB and run `windows/dump_info.cmd` once more. Check the clip on a computer.
10. Only if that clip is good: try XAVC HS 4K, then De-Squeeze Display at 1.3x and 2.0x.
11. To return to stock: battery out for 10 seconds, or `open_gate_putback.cmd`.

**5.7K: 5760 × 3840, about 300 Mbps, no B frames (new 2026-11-28, NOT RUN ON ANY FX30)**

This is the A7 IV's working 5.7K state built for the FX30. The sensor side is the 4K open gate's, which records on FX30s: the same 5952 × 3968 window, the same sensor registers. Three things differ:

| | 4K open gate | 5.7K |
|---|---|---|
| First-stage picture (after the first scaler) | 4336 × 2438, squeezed | **5760 × 3840**: 0.968 of the sensor window in both directions, so real 5.7K rows and columns |
| Output | 3840 × 2560 | **5760 × 3840**, one to one from the first stage, in a 30.8 MB buffer the camera has but does not use for movies |
| Encoder | one core, the menu's bit rate, B frames | **both cores, about 300 Mbps on the 100M record settings, I and P frames only** |

- **No B frames** is not a taste choice: on the A7 IV, 5.7K with B frames repeated frames, and I and P only fixed it. Each frame then depends only on earlier ones.
- **300 Mbps** applies to the record settings of 100 Mbps and more (the figures of Sony's own unused 5760 × 3240 format). Lower settings keep their rate.
- The MP4 headers say 5760 × 3840 (`open_gate_apply_57_no_meta.cmd` leaves them at 3840 × 2160).
- No raw-buffer step is needed: the sensor side is unchanged.

What was checked, all on the FX30's own code in emulation: the picture records pass every rule the stock records obey; the camera's scaler takes the whole 5760 × 3840 picture; its memory manager opens the 30.8 MB buffer; its encoder tables accept every changed format and its codec's memory need fits; the MP4 writer gives 5760 × 3840 for every request; and each step writes nothing over the 4K state and the other way round.

What is not known: everything on a camera. The FX30 has never been asked for a first-stage picture this wide or for a 22-megapixel encode. If it cannot do it, expect a restart or a broken file when MOVIE starts or when recording starts; a battery pull clears it.

How to run it:

1. Set File Format **XAVC S 4K**, 24p (25p on a PAL camera), a 100M or higher record setting, SteadyShot **Off or Standard** (not Active), S&Q and Proxy off. Use a fast card (V90 or CFexpress Type A): 300 Mbps is 37 MB a second.
2. Cold boot (battery out for 10 seconds), STILL, `check_readonly.cmd`: READY. Do not apply the 4K open gate first: 5.7K is a state of its own.
3. `open_gate_apply_57.cmd`: four steps (K5, K16, K19, S16), then the read-only session in MOVIE. It should say the sensor and records AGREE and the verdict READY.
4. Record 10 seconds. Then, still in MOVIE, `dump_info_57.cmd`.
5. Send `camera_private`, and for the clip: its size and bit rate (MediaInfo), whether every frame is different (no repeats), and one frame.
6. Put back: battery out for 10 seconds, or `open_gate_putback_57.cmd`.

Do not play 5.7K clips back on the camera. Do not use XAVC HS for the first test (its 4:2:2 settings already restart the camera at 3840 × 2560).

**Variant B (an A/B test of the sensor step)**

The default sensor step is variant **A**. Variant **B** is the same design with two values changed, the ones a tester reported clean colour with in issue 1:

| | A (default) | B |
|---|---|---|
| First phase-detect row told to the image processor | 121 (the rule every stock mode obeys) | 145 (window row + 51, as in the stock 4K mode) |
| Read-out length | 2,014 line periods (stock rule) | 2,020 |
| Sensor registers, picture records, every other step | the same | the same |

I do not know that B is right; it does not follow the firmware's own rule. It is there so that one session can answer the question.

- **Use A first.** If A gives a full 2560-row picture with right colours, there is nothing to switch.
- **If A gives a full picture but wrong colours** (the closing dump said AGREE): set STILL, run `open_gate_switch_to_b.cmd` (two steps, then the read-only session in MOVIE), record again and compare. `open_gate_switch_to_a.cmd` goes back.
- **If A does not give a full picture,** B will not help: the sensor registers are the same in both. Send the dumps.
- Reports show which variant is in memory (`sensor design in memory: A` or `B`). Please say which variant each clip was recorded with.

**If the camera restarts by itself** at any point: do not pull the battery. Set STILL, connect USB, run `windows/dump_info.cmd`, and only then pull the battery for 10 seconds. The image processor keeps its own log across a restart without power loss, and the dump reads it.

**Please send back**

- The zipped `windows/camera_private` folder, with the stock movie baseline, the closing dump of the apply and the dump after recording in it.
- One frame of the clip (or the clip): does the picture fill all 2560 rows, and are the colours right?
- What the rear screen showed in MOVIE before recording: the whole 3:2 picture, or lines, wrong colours, black parts, flicker.
- The clip, or its properties: size, frame rate, codec. Do the same with XAVC S 4K if you can.
  - **Field of view:** a still photo of the same scene from a tripod, so we can see how much of the sensor height the clip has (expected: 96% of the photo's width and height, centred).
  - **MediaInfo:** `mediainfo --Output="Video;%Width%x%Height% original %Width_Original%x%Height_Original%" FILE` should give 3840x2560 with no "original" size. ffprobe cannot show the header change: it reads the size from the stream.
  - **Editors:** whether Resolve or Premiere opens the original file at 3:2.
- Autofocus: does it find and hold focus on a subject near the top or bottom of the 3:2 frame?
- The rear screen with De-Squeeze Display Off, 1.3x and 2.0x: a phone photo with something round in the picture helps.
- Whether the focus and tracking frames sit on the subject with De-Squeeze Display Off.
- **One check after a power-off.** When you are done: switch the camera off and on with the power switch (no battery pull), set STILL, run `windows/check_readonly.cmd`, and include that folder. It tells us whether the power switch removes the patch on the FX30.
- Your settings: file format and record setting, frame rate, NTSC or PAL, base ISO (Cine EI or Log), SteadyShot.

**If the camera misbehaves** (grey lines, flicker, restart, freeze, recording that stops by itself): do not pull the battery straight away if the camera still responds. Set STILL, connect USB, run `dump_info.cmd`, and send the folder. Then pull the battery for 10 seconds. If the camera does not respond at all, just pull the battery. `open_gate_apply_no_screen.cmd` applies open gate without the screen step.

**If the apply stops part-way:** it says at which step. Pull the battery for 10 seconds to be sure of the camera's state, and send the folder.

**To remove only the screen step:** set STILL and run `windows/screen_putback.cmd`.

**The optional playback step** (`playback_fix_apply.cmd`, after an apply or on its own; NOT RUN ON ANY CAMERA): it makes the camera open playback with the A7 IV's 7690 × 4320 channel, which the A7 IV uses to play the same clips. It changes four instructions and one table word of the camera's AV program; its library refuses unless the processors' caches can be made to fetch the new instructions. Then: open an ordinary 16:9 clip first, then ONE open-gate clip. If it says "Unable to display", do not try again: leave playback and report. `playback_fix_putback.cmd` or a battery pull removes it.

## External flash with the electronic shutter (new test, 2026-11-27, NOT RUN ON ANY CAMERA)

The FX30 has no mechanical shutter, and Sony does not let it use a shoe flash. The ZV-E1, which also has only an electronic (rolling) shutter, does: Sony gives it a flash sync speed of 1/30 s. The FX30's firmware turned out to have the whole flash system, not empty stubs. Flash is kept off by three pieces of data, and this step changes all three in the camera's memory:

1. **The rules.** While the shutter is electronic, the camera forces Flash Mode to Off and greys it out. The step makes the FX30 take the ZV-E1's path there: two pointers in the rule tables change.
2. **The menus.** The FX30 hides every flash menu item for its own model. The step shows the same items the FX3 build shows: Flash Mode and its choices, Flash Comp., Exp.comp.set, Red Eye Reduction and External Flash Set., which is 12 flags. Wireless Flash stays hidden and off.
3. **The shoe table.** The FX30's copy of the table that turns an accessory's shoe ID into an input reports a Sony flash as "not supported". The step maps the three flash IDs as the FX3 does: Multi Interface flash, older flash, and the radio commander.

The image processor's own flash timing needs no change as far as the firmware shows. It times the flash from the sensor's exposure, and it is the same code in bodies that allow flash with the electronic shutter (A1, ZV-E1) and bodies that do not (A7 IV, A6700). Before any of this was built, the camera's own rule engine was run in emulation with the change. It frees Flash Mode exactly as the ZV-E1 does, after one switch to Movie and back. The step's three libraries were run in emulation against a model of the camera's memory, in 33 cases.

**Two things the firmware cannot tell:**

- whether the FX30's shoe has the flash contacts wired;
- whether the flash fires inside the exposure.

**Limits, from the sensor's read-out time:** with a rolling shutter every row must be exposing when the flash fires, so the shutter has to stay open longer than the read-out. Expect full-frame flash only at about **1/15 s or slower** (perhaps 1/30 s; the test is meant to find out). Faster speeds give a lit band. No high-speed sync, no wireless flash.

**How to test** (separate from open gate; it can be applied on its own or together with it):

1. Run `check_readonly.cmd` first, if there is no check from this power-on. Its identity lines must say SAME.
2. Set STILL (Manual Exposure is best). Take the flash **off** the camera, or switch it off. Run `flash_apply.cmd`.
3. Unplug USB. **Press MODE, choose Movie, wait two seconds, then choose Manual Exposure again.** The camera only re-checks the shutter type when it leaves the still modes; without this, Flash Mode stays greyed out.
4. Fit a Sony Multi Interface flash (for example HVL-F28RM, F46RM, F60RM) and switch it on. Set the **flash** to **manual power**, low (1/16 or 1/32). Do not use TTL, wireless or high-speed sync.
5. MENU > Exposure/Color > Flash > Flash Mode: choose **Fill-flash**. Note whether the Flash menu is there and whether Flash Mode is greyed out.
6. Shutter **1/8 s**, ISO 400 or lower, lens cap off, a wall or card at 1 to 2 m. Take one still. Did the flash fire? Is the frame lit evenly, lit in a band, or not lit?
7. Then one still each at 1/15 s and 1/30 s: where does a dark band start?
8. With the flash still on the camera and switched on, plug USB in (a still mode) and run `flash_check.cmd`. Send the newest folders in `windows/camera_private` with your answers and the stills.

**What each outcome means:**

| What you see | What it tells us |
|---|---|
| The Flash menu is not there | The menu part did not take; send `flash_check` |
| Flash Mode greyed out even after Movie and back | The rule part did not take; send `flash_check` and say whether you went to Movie and back |
| Flash Mode usable, but the camera says no flash is attached, or the flash's ready lamp never reaches the camera | The shoe may not have the flash contacts wired (hardware) |
| The flash fires, but the frame is dark | The trigger time does not fall inside the exposure |
| Lit at 1/8 s, a band at 1/15 s or 1/30 s | Expected: that is the read-out limit; tell us where it starts |

**If anything goes wrong:** if the camera shuts down or freezes when the flash is attached or switched on, take the flash off and pull the battery for 10 seconds. That returns everything to stock. `flash_putback.cmd` also puts the step back; the flash ban returns at the next switch to Movie and back. The step writes nothing unless every byte around its 17 places, and the whole shoe table, are exactly as in FX30 6.01.

## No card-speed check: XAVC S-I on any card, an NVMe drive in a CFexpress adapter (new step, 2026-11-27, NOT RUN ON ANY CAMERA)

**Why the camera refuses.** Before a movie recording the camera decides, for each slot, whether the card is fast enough for the movie setting. One function of its recorder library does this (`libmpr.so`, `RateCheck::GetMediaTransferRateInh`):

- **The card's speed** comes from the card, in Mbps:
  - SD: Class 10 counts as 80, U3 or V30 as 240, V60 as 480, V90 as 720. V60 and V90 count only on a UHS-II bus; on UHS-I they count as 240 (as read from the firmware; not checked on a camera).
  - CFexpress: the card's VPG profile, when it has one.
  - **A CFexpress card without VPG counts as 240.** An NVMe drive in a CFexpress Type A adapter is such a card.
- **Each movie setting has a required level**, from Sony's tables:
  - XAVC S-I 4K and FHD need **V90** (more than 600). A second set of S-I rows asks for CFexpress VPG200 (more than 1350); which camera state selects it is not known yet.
  - 200 Mbps XAVC HS and S need V60 (more than 400).
  - 100 Mbps needs V30 (more than 120).
  - V60 and V90 also need the card formatted exFAT.
- **When the card is below the level,** the camera marks that slot "not recordable" and shows its message that the card cannot record this format (the V90 message for S-I).

So an NVMe drive in an adapter can record up to 100 Mbps, but not S-I and not 200 Mbps. Lowering S-I's level from V90 to V60 would not help it (240 is below both), so this step removes the check instead.

**What the step changes:** two instructions of that function become "do nothing". They are the two places that store the "too slow" mark.
- A setting missing from Sony's tables is still refused.
- Writing to the card, and what the camera does when a card cannot keep up, are not changed.

**What that means for you:**
- The camera starts any movie setting on any card it accepts.
- If the card or drive cannot keep up, the camera's buffer fills and it stops the recording with its own card-write message.
- For scale: XAVC S-I 4K is 240 Mbps (30 MB/s) at 24p and up to 600 Mbps (75 MB/s) at 60p. NVMe drives are much faster than that; the adapter's heat and power draw are the open question.
- The step does not make the camera accept a drive it refuses to mount or format.

**Checks done (offline):**
- The camera's own function was run in emulation, before and after the change, for every check type, card speed and file system. After the change no card is ever marked too slow; the "not in the tables" refusal and everything else the function returns are unchanged.
- The step's three programs (V18 check, V19 apply, V20 put back) were run in emulation against a model of the camera's memory, in 27 cases, including the patched code run end to end.
- The program writes nothing unless libmpr.so's header and the whole check (636 bytes) are exactly the 6.01 file's.

**How to test** (separate from open gate; it can be applied on its own or together with it):

1. Run `check_readonly.cmd` first, if there is no check from this power-on. Its identity lines must say SAME.
2. In a still mode, run `cardspeed_apply.cmd`.
3. Unplug USB. Set Movie, then File Format **XAVC S-I 4K** (or the setting your card was refused for).
4. **Take the card out and put it back** (or change File Format to something else and back). The camera works out "card fast enough" when a card is mounted or a movie setting changes, so this step must come after the apply.
5. Is the "cannot record with this card" message gone? Record 30 seconds, then a few minutes. Does it run to the end, or does the camera stop it (with which message)?
6. Check the clip on a computer.
7. Plug USB in again (a still mode) and run `cardspeed_check.cmd`. Send the newest folders in `windows/camera_private` with your answers. Please name the card, or the adapter and the NVMe drive, the file format and the frame rate.

**What each outcome means:**

| What you see | What it tells us |
|---|---|
| The message is still there after taking the card out and back | Send `cardspeed_check`. If it says APPLIED, another check is involved and we need your report |
| Recording starts, then the camera stops it with a write message | The card or drive cannot keep up with that setting (or the adapter slows down when hot) |
| Recording runs to the end and the clip plays | The step works for that card and setting |

**To return to stock:** `cardspeed_putback.cmd`, then take the card out and back. Or pull the battery for 10 seconds.

## Questions from the first runs

- **Do PAL and NTSC need different values?** No. The sensor registers and table values are the same. Only some time values inside the stored mode records differ, and the sensor step detects which set the camera holds and writes the matching one.
- **`read failed -21` (ten per write step).** The program tries to read the entries of `/proc/driver/pcie` as files, and some are directories. Harmless; now listed as notes.
- **`truncated at 2048 bytes` (two per dump, also on a stock camera).** A `/proc` file longer than the program's copy limit. Harmless; now listed as notes.
- **The values suggested in issue 1** (LC 147, read-out 2020) are not used. In the firmware that LC value is always 25 + 48 × the sensor's first phase-detect block, for every mode, never "window row + 51" (the DCI and Super 35 windows contradict that). The issue does not say whether that state also changed the sensor's registers. If it did not, the two values fitted the picture side to a sensor still on the stock window. If it did, they come from a state that worked. So they are carried as **variant B**, to be tried only if the default shows wrong colour. If you have a dump (`dump_info`) of a state with clean colour and a full picture, please send it: it shows the sensor's registers and settles this.

## If something stops

Every stop prints a reason and "Nothing was sent" or what was sent. Please send that text. Common ones:

- *the camera is in service mode but that device has no libusb driver yet*: expected on the first run. Do the Zadig step for the new device and run again.
- *macOS did not let go of the camera's mass-storage driver*: on macOS (observed on 27.2), detaching Apple's mass-storage driver can fail even with admin rights when the kit is started outside Terminal (for example, from a GUI app or launchd). Run the kit from Terminal (such as a `.command` launcher in the `macos` folder). Nothing was sent.
- *DeviceInfo.xml is not the file of the 6.01 update*: another firmware or model. Nothing further is sent.
- *DIFFERS from the 6.01 update* in a check: not an FX30 on 6.01 (an FX3, FX2 or A7 IV gives this too). The apply will not start.
- *the stored records hold neither timing variant*: the camera's mode records are not what the 6.01 software computes. Nothing was written; send the folder.
- *a libJit.so is already on the service partition*: a session broke half-way. A file of this kit (v1 or v2) is now removed automatically at the next run. For a file of another kit, the message prints its SHA-256: run the read-only check with `--remove-library` and that value.

## What is in here

- `windows/`: the launchers, `setup.cmd`, and `tools/`:
  - the scripts, the pinned program files and their source;
  - the patch designs of every step;
  - the builders and emulations of the designs (`tools/modding/fx30`);
  - the external-flash step: its own helper source `tools/camera_tests/CT6_memory_read_check/helper_fx30/fx30flash.c` (libraries F18 check, F19 apply, F20 put back), its design `tools/modding/designs/fx30flash_v2.json`, the emulation of the camera's rule engine (`tools/modding/fx30/emu_exclusion_fx30.py`) and of the three libraries (`helper_fx30/emu_fx30_flash.py`).
  - the card-speed step: its own helper source `helper_fx30/fx30cardspeed.c` (libraries V18 check, V19 apply, V20 put back), its design `tools/modding/designs/cardspeed_off_fx30_v1.json`, the decoder that finds the check and its patch in any of these cameras' firmware and runs it in emulation (`tools/modding/fx30/media_rate_check.py`), and the emulation of the three libraries (`helper_fx30/emu_fx30_cardspeed.py`).
- `macos/`: `setup.command` and one `.command` launcher per Windows launcher; they run `windows/tools`.
- `android/FX30-OpenGate.apk`: the phone app, carrying `windows/tools` as published here.
- `PORT_NOTES.md`: how the open gate was built for the FX30, what was checked and how, the address map, and what is not known.

Built on [Sony-PMCA-RE](https://github.com/ma1co/Sony-PMCA-RE) (vendored under `windows/tools/third_party`, MIT licence).

## Optional: Third-Party E-Mount Lens Filter Bypass (`lensaf_fx30_v1`)

> **OFFLINE-EMULATED ONLY — not yet tested on physical hardware.**

Optional, strictly RAM-only coprocessor step (`readcheck.c` LEVEL 16 apply / LEVEL 17 put back) that makes `cp_Mount_IsModelIdFiltered` always return `0` (ILME-FX30 6.01, site `0x9f1458`, `42f21f00` -> `00207047`, 12 callers). Zero flash writes; cleared on battery pull / cold boot. See [`contrib/fx30/lensaf/README.md`](contrib/fx30/lensaf/README.md).

## Additional RAM-Only Features (Wave 11–13)

> **Status: `OFFLINE-EMULATED ONLY — not yet tested on physical hardware.`**

All features below are strictly RAM-only (zero flash/NVRAM writes; a 10-second cold boot battery pull returns the camera to stock):

- **Volatile Movie-only `HsTypeToIndex` & 5.7K Open Gate (`VH41`/`VH42`, `KV43`/`KV44`):** `fx30_apply.py vol-hstype` / `vol-hstype-putback` and `apply57-vol` / `putback57-vol` (avoids writing `0x0155d630` / `BKID 0x00030072`). See `contrib/fx30_volatile_og57cp/`.
- **HEVC All-Intra XAVC S-I 4K (`ogfilesih2560_fx30_v1`, `s29`/`s30`):** See [`contrib/fx30/sihevc/README.md`](contrib/fx30/sihevc/README.md).
- **One-Button Dual Base ISO Toggle (`dualbaseiso_fx30_v1`, `q36`/`q37`/`q38`):** 800 <-> 2500 toggle on FX30 6.01. See [`contrib/fx30/dualbaseiso/README.md`](contrib/fx30/dualbaseiso/README.md).
- **Full-Frame H.265 (HEVC) 4K 29.97p (`ntsc30_hevc_fx30_v1`):** standalone `libJit_fx30_ntsc30hevc_{apply,putback}.so`. See [`windows/tools/modding/ntsc30_hevc/README.md`](windows/tools/modding/ntsc30_hevc/README.md).
- **USB-C 3.0 SSD Slot-2 Redirection (FX30 6.01):** See [`windows/tools/camera_tests/CT6_memory_read_check/usb_ssd_ram/README.md`](windows/tools/camera_tests/CT6_memory_read_check/usb_ssd_ram/README.md).
- **Worldwide 5 GHz Wi-Fi Unlock (`QCA6174A`, FX30 6.01):** standalone `libJit_fx30_wifi5ghz_{apply,putback}.so`. See [`contrib/fx30-6.01-wifi-5ghz/README.md`](contrib/fx30-6.01-wifi-5ghz/README.md).
- **FX2-Style AWB Priority (`awbprio97_fx30_v1` / `awbprio88_fx30_v1`, `AW16`/`AW17` and `AE16`/`AE17`, `ILME-FX30 6.01`, `OFFLINE-EMULATED ONLY`):** volatile `cpapp-b.bin` RX `LDRB.W` overrides (`0x241376` White / `0x241380` Ambience, 3 aligned 4-byte words preserving flanking halfwords; zero BK4/backup writes). `fx30_apply.py awbprio` (`erlla-97` `-1/0/97`, Erlla M10 custom tuning) or `awbprio-88` (`fx2-stock-88` `-1/0/88`, exact official `ILME-FX2 1.01` BK4 factory values), with `-putback`. No guarantee of improved white balance in every scene. *(Note: third-party lens filter bypass is already covered by `lensaf_fx30_v1` above.)*
