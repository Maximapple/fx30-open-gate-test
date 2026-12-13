#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Build the FX30 6.01 1080p 59.94p/50p 6K-oversampling design JSON and C header.

  python -B windows/tools/modding/fx30/gen_fx30_fhd60_oversample.py [--cpapp PATH]

Clean-room verified against FX30 6.01 cpapp-b.bin (load base 0x108000):
  - LiveGetMode (0x00a7c1b8) and RecGetMode (0x0046bc00) redirect 1080p 59.94p/50p
    from 0x0B20 (Col 4, 1984x1116 3x3 skip) to stock 4K60 mode 0x0820 (Col 1,
    5952x3348 6K 1:1 readout, HMAX=340, VMAX=3528 NTSC / 4230 PAL, 15.81 ms active).
  - Enforces 3 Thumb-2 code-anchor guards on both code pages and 4 read-only stock
    sensor-window guards on APPLY (refuses if Open Gate L5/B5/K5 widened 0x0820).

OFFLINE-EMULATED ONLY — not yet tested on physical hardware (see fx30#33 for Stage 1).
"""
import argparse
import hashlib
import json
import os
import struct
from pathlib import Path

BASE = 0x108000
EXPECTED_CPAPP_SHA256 = "2877ba56332e9157bfea7610b2ac8561e6edfbea9c26ff8bafa0531f8fe3a247"

ROOT = Path(__file__).resolve().parents[4]
DESIGN_OUT = ROOT / "windows/tools/modding/designs/fhd60_oversample_fx30_v1.json"
HEADER_OUT = ROOT / "windows/tools/camera_tests/CT6_memory_read_check/helper/expected_sites_fhd60_oversample_fx30_v1.h"

SITE_PAGES = [0x0046B000, 0x00A7C000]

SITES_SPEC = [
    ("A1", "LiveGetMode", 0x00A7C2B8, 1, "4ff43266", "4ff40266", "mov.w r6, #0xb20 -> mov.w r6, #0x820"),
    ("A2", "LiveGetMode", 0x00A7C2BC, 1, "4ff43261", "4ff40261", "mov.w r1, #0xb20 -> mov.w r1, #0x820"),
    ("A3", "RecGetMode",  0x0046BD9C, 0, "4ff43266", "4ff40266", "mov.w r6, #0xb20 -> mov.w r6, #0x820"),
    ("A4", "RecGetMode",  0x0046BDA0, 0, "4ff43261", "4ff40261", "mov.w r1, #0xb20 -> mov.w r1, #0x820"),
]

CODE_ANCHORS_SPEC = [
    (0x0046BD78, 0, "4ff402664ff40261", "RecGetMode 4K60 path mov.w r6, #0x820; mov.w r1, #0x820"),
    (0x0046BD88, 0, "4ff438614ff43866", "RecGetMode 1080p low-fps path mov.w r1, #0xb80; mov.w r6, #0xb80"),
    (0x00A7C2A8, 1, "4ff402664ff40261", "LiveGetMode 4K60 path mov.w r6, #0x820; mov.w r1, #0x820"),
]

SENSOR_GUARD_PAGES = [0x00D10000, 0x00E02000, 0x00E03000, 0x01038000]

SENSOR_GUARDS_SPEC = [
    (0x00D10E12, 0, "9601", "crop[2] (0x0820) start row 406 (L5/B5/K5=94)"),
    (0x00E027F0, 1, "140d", "stream0[2] (0x0820) height 3348 (L5/B5/K5=3968)"),
    (0x00E030E2, 2, "9601", "lc[2] (0x0820) reg start row 406 (L5/B5/K5=94)"),
    (0x01038D5D, 3, "e7",   "register matrix col 1 first_row low byte 0xe7 (L5/B5/K5=0xaf)"),
]


def resolve_cpapp(cli_path):
    candidates = []
    if cli_path:
        candidates.append(Path(cli_path))
    for var in ("FX30_CPAPP_B",):
        if os.environ.get(var):
            candidates.append(Path(os.environ[var]))
    for var in ("FX30_FW_ROOT", "FX30_FW_DIR"):
        if os.environ.get(var):
            fw = Path(os.environ[var])
            candidates.extend([fw / "nflasha8/cpapp-b.bin", fw / "nflasha8_unpacked/cpapp-b.bin"])
    candidates.extend([
        ROOT / "windows/work/extracted/fx30_601/0700_part_image/dev/nflasha8/cpapp-b.bin",
        ROOT / "windows/work/extracted/fx30_601/0700_part_image/dev/nflasha8_unpacked/cpapp-b.bin",
    ])
    for cand in candidates:
        if cand.is_file():
            data = cand.read_bytes()
            sha = hashlib.sha256(data).hexdigest()
            if sha != EXPECTED_CPAPP_SHA256:
                raise SystemExit(f"cpapp-b.bin sha256 mismatch at {cand}: got {sha}, expected {EXPECTED_CPAPP_SHA256}")
            return data
    raise SystemExit("FX30 6.01 cpapp-b.bin not found; pass --cpapp or set FX30_CPAPP_B / FX30_FW_DIR")


def _fmt_bytes(hx, pad=0):
    raw = list(bytes.fromhex(hx))
    if pad:
        raw = raw + [0] * (pad - len(raw))
    return "{" + ", ".join(f"0x{b:02x}" for b in raw) + "}"


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--cpapp", help="Path to FX30 6.01 cpapp-b.bin")
    args = ap.parse_args()
    cp = resolve_cpapp(args.cpapp)

    # Verify DriveModeArr (0x00d10d68), column_map (0x010397fc?), stream0 (0x00e0278a)
    mode_ids = struct.unpack_from("<31I", cp, 0x00D10D68 - BASE)
    i_0b20 = mode_ids.index(0x0B20)
    i_0820 = mode_ids.index(0x0820)
    s0_0b20 = struct.unpack_from("<19H", cp, 0x00E0278A - BASE + i_0b20 * 38)
    s0_0820 = struct.unpack_from("<19H", cp, 0x00E0278A - BASE + i_0820 * 38)
    assert (s0_0b20[4], s0_0b20[13]) == (1984, 1116), f"0x0B20 stream0={s0_0b20}"
    assert (s0_0820[4], s0_0820[13]) == (5952, 3348), f"0x0820 stream0={s0_0820}"

    patches = []
    for sid, fn, addr, pg_idx, old_hx, new_hx, note in SITES_SPEC:
        assert (addr & ~0xFFF) == SITE_PAGES[pg_idx]
        off = addr - BASE
        assert cp[off:off + 4] == bytes.fromhex(old_hx), f"{sid} mismatch at 0x{addr:08x}"
        patches.append({
            "id": sid,
            "function": fn,
            "ram_address": f"0x{addr:08x}",
            "file_off": f"0x{off:x}",
            "page": f"0x{SITE_PAGES[pg_idx]:08x}",
            "length": 4,
            "old": old_hx,
            "new": new_hx,
            "note": note,
        })

    guards = []
    for kind, pages, spec in (
        ("code_anchor", SITE_PAGES, CODE_ANCHORS_SPEC),
        ("sensor_window", SENSOR_GUARD_PAGES, SENSOR_GUARDS_SPEC),
    ):
        for addr, pg_idx, hx, note in spec:
            assert (addr & ~0xFFF) == pages[pg_idx]
            raw = bytes.fromhex(hx)
            off = addr - BASE
            assert cp[off:off + len(raw)] == raw, f"{kind} guard mismatch at 0x{addr:08x}"
            for _, _, s_addr, _, _, _, _ in SITES_SPEC:
                assert not (addr < s_addr + 4 and s_addr < addr + len(raw))
            guards.append({
                "kind": kind,
                "ram_address": f"0x{addr:08x}",
                "file_off": f"0x{off:x}",
                "page": f"0x{pages[pg_idx]:08x}",
                "length": len(raw),
                "bytes": hx,
                "note": note,
            })

    design = {
        "schema_version": 1,
        "design": "fhd60_oversample_fx30_v1",
        "model": "ILME-FX30",
        "firmware": "6.01",
        "status": "OFFLINE-EMULATED ONLY — not yet tested on physical hardware (Stage 1 tested in fx30#33)",
        "artifact": "cpapp-b.bin",
        "load_base": f"0x{BASE:08x}",
        "artifact_sha256": {"cpapp-b.bin": EXPECTED_CPAPP_SHA256},
        "steps": {"apply": "O41", "putback": "O42"},
        "levels": {"O41": 3441, "O42": 3442},
        "site_pages": [f"0x{p:08x}" for p in SITE_PAGES],
        "sensor_guard_pages": [f"0x{p:08x}" for p in SENSOR_GUARD_PAGES],
        "patches": patches,
        "guards": guards,
    }
    DESIGN_OUT.write_text(json.dumps(design, indent=2) + "\n", encoding="utf8")

    h_lines = [
        "/* SPDX-License-Identifier: GPL-3.0-only */",
        "/* Auto-generated by windows/tools/modding/fx30/gen_fx30_fhd60_oversample.py — do not edit manually.",
        " * ILME-FX30 FW 6.01: 1080p 59.94p/50p 6K oversampling (O41 apply / O42 putback).",
        " * A1/A2: LiveGetMode (0x00a7c2b8/bc). A3/A4: RecGetMode (0x0046bd9c/a0).",
        " * Changes 1080p 59.94p/50p drive mode in r6 and r1 from 0x0b20 (Col 4, 3x3 skip)",
        " * to 0x0820 (Col 1, 6K 1:1 5952x3348).",
        " *",
        " * Stock sensor-window guards (read-only precheck on APPLY):",
        " * Refuses if Open Gate L5/B5/K5 widened 0x0820 to 3968 rows (~18.8 ms > 16.68 ms 59.94p budget). */",
        "#ifndef EXPECTED_SITES_FHD60_OVERSAMPLE_FX30_V1_H",
        "#define EXPECTED_SITES_FHD60_OVERSAMPLE_FX30_V1_H",
        "",
        "enum {",
        f"    SITE_COUNT = {len(SITES_SPEC)},",
        f"    SITE_PAGE_COUNT = {len(SITE_PAGES)},",
        f"    CODE_ANCHOR_COUNT = {len(CODE_ANCHORS_SPEC)},",
        f"    SENSOR_GUARD_COUNT = {len(SENSOR_GUARDS_SPEC)},",
        f"    SENSOR_GUARD_PAGE_COUNT = {len(SENSOR_GUARD_PAGES)},",
        "};",
        "",
        "struct site {",
        "    unsigned int addr;",
        "    unsigned int page;",
        "    unsigned char stock[4];",
        "    unsigned char target[4];",
        "};",
        "",
        "struct guard {",
        "    unsigned int addr;",
        "    unsigned int page;",
        "    unsigned int len;",
        "    unsigned char bytes[16];",
        "};",
        "",
        "static const unsigned int site_pages[SITE_PAGE_COUNT] = {",
    ]
    for p in SITE_PAGES:
        h_lines.append(f"    0x{p:08x}U,")
    h_lines.append("};")
    h_lines.append("")
    h_lines.append("static const struct site expected_sites[SITE_COUNT] = {")
    for sid, fn, addr, pg_idx, old_hx, new_hx, note in SITES_SPEC:
        h_lines.append(
            f"    {{0x{addr:08x}U, {pg_idx}U, {_fmt_bytes(old_hx)}, {_fmt_bytes(new_hx)}}}, /* {sid}: {fn} {note} */"
        )
    h_lines.append("};")
    h_lines.append("")
    h_lines.append("static const struct guard code_anchors[CODE_ANCHOR_COUNT] = {")
    for addr, pg_idx, hx, note in CODE_ANCHORS_SPEC:
        raw_len = len(hx) // 2
        h_lines.append(
            f"    {{0x{addr:08x}U, {pg_idx}U, {raw_len}U, {_fmt_bytes(hx, 16)}}}, /* {note} */"
        )
    h_lines.append("};")
    h_lines.append("")
    h_lines.append("static const unsigned int sensor_guard_pages[SENSOR_GUARD_PAGE_COUNT] = {")
    for p in SENSOR_GUARD_PAGES:
        h_lines.append(f"    0x{p:08x}U,")
    h_lines.append("};")
    h_lines.append("")
    h_lines.append("static const struct guard sensor_guards[SENSOR_GUARD_COUNT] = {")
    for addr, pg_idx, hx, note in SENSOR_GUARDS_SPEC:
        raw_len = len(hx) // 2
        h_lines.append(
            f"    {{0x{addr:08x}U, {pg_idx}U, {raw_len}U, {_fmt_bytes(hx, 16)}}}, /* {note} */"
        )
    h_lines.append("};")
    h_lines.append("")
    h_lines.append("#endif")
    HEADER_OUT.write_text("\n".join(h_lines) + "\n", encoding="utf8")
    print(f"Wrote {DESIGN_OUT.relative_to(ROOT)} and {HEADER_OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
