#!/usr/bin/env python3
"""Generate hs10bit_fx30_v1 and ntscpal_fx30_v1 design JSONs, PB_H headers, and libJit_fx30_{HS,NP}{36,37,38}.so for ILME-FX30 6.01.

Implements Erlla Method 13 as two independent 100% volatile RAM-only appFw.so step sets:
  1. hs10bit_fx30_v1 (HS36/HS37/HS38, 55 sites, 220 bytes in .text seg0): suppresses XAVC HS 4:2:2 10bit
     playback environment caution 0x3bd -> 0x407 (CAUTION_ID_NO_CAUTION_DISPLAY). Takes effect immediately in RAM.
  2. ntscpal_fx30_v1 (NP36/NP37/NP38, 2 sites, 8 bytes): skips "Running on NTSC." (0x300) / "Running on PAL." (0x308)
     modal checks in rep_boot_controller::init. Applies to warm standby/resume cycles only (not cold boot).

Zero flash, NAND, Backup.bin, or sdboot-loader writes.
OFFLINE-EMULATED ONLY -- not yet tested on physical hardware.

Usage:
  python build_suppress_popups_fx30.py [--appfw PATH] [--compile]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
HERE = Path(__file__).resolve().parent
CT6 = ROOT / "windows/tools/camera_tests/CT6_memory_read_check"
DESIGNS_DIR = ROOT / "windows/tools/modding/designs"
PB_C = HERE / "suppress_popups_pb.c"

APPFW_SHA256 = "72d9136ff0ace1a10220f3da354fb61b1b8aa61236b62f5a42d5cbe4afb24883"
RODATA_START = 0x2F8BBC0

NTSCPAL_PATCHES = [
    ("NTSCPAL-boot-1", 0x02324D64, 0x02324D64, "f5300034", "87010014", "rep_boot_controller::init", "cbz w21, #0x2325380 -> b #0x2325380 (skip NTSC/PAL modal 1)"),
    ("NTSCPAL-boot-2", 0x02325234, 0x02325234, "35040034", "21000014", "rep_boot_controller::init", "cbz w21, #0x23252b8 -> b #0x23252b8 (skip NTSC/PAL modal 2)"),
]

NTSCPAL_GUARDS = [
    (0x00000000, 0x00000000, 16, "7f454c46020101030000000000000000", "ELF64 header magic"),
    (0x02324D54, 0x02324D54, 16, "7d2a1894150040b9e00313aa7cf21d94", "rep_boot_controller::init NTSC/PAL site 1 pre-guard"),
    (0x02324D68, 0x02324D68, 16, "a0af40b9e00400341f040071e0040054", "rep_boot_controller::init NTSC/PAL site 1 post-guard"),
    (0x02325224, 0x02325224, 16, "49291894150040b9e00313aa48f11d94", "rep_boot_controller::init NTSC/PAL site 2 pre-guard"),
    (0x02325238, 0x02325238, 16, "a0af40b9600300341f04007160030054", "rep_boot_controller::init NTSC/PAL site 2 post-guard"),
]

HS10BIT_OPROW_OFFS = (
    0x0205497C, 0x020549A0, 0x020549C0, 0x020549E0, 0x02054A00, 0x02054A20,
    0x02054A40, 0x02054A60, 0x02054A80, 0x02054AA0, 0x02054AC0, 0x02054AE0,
    0x02054AFC, 0x02054B1C, 0x02054B3C, 0x02054B5C, 0x02054B7C, 0x02054BA0,
    0x02054BC0, 0x02054BE0, 0x02054C00, 0x02054C20, 0x02054C40, 0x02054C60,
    0x02054C80, 0x02054CA0, 0x02054CC0, 0x02054CE0, 0x02054D00, 0x02054D1C,
    0x02054D38, 0x02054D54, 0x02054D70, 0x02054D8C, 0x02054DAC, 0x02054DCC,
    0x02054DEC, 0x02054E0C, 0x02054E2C, 0x02054E4C, 0x02054E6C, 0x02054E8C,
    0x02054EAC, 0x02054ECC,
)

HS10BIT_PATCHES = [
    ("HS10-rec-branch", 0x01CCC4A0, 0x01CCC4A0, "e1020054", "17000014", "RecSettingSelect", "b.ne #0x1ccc4fc -> b #0x1ccc4fc (skip 0x3bd push on 0xb4)"),
    ("HS10-fmt-branch", 0x01CDB504, 0x01CDB504, "81040054", "24000014", "FileFormatSelect", "b.ne #0x1cdb594 -> b #0x1cdb594 (skip 0x3bd push on 0xb4)"),
    ("HS10-get-1", 0x01E55B6C, 0x01E55B6C, "a0778052", "e0808052", "caution_getter_1", "mov w0, #0x3bd -> mov w0, #0x407"),
    ("HS10-get-2", 0x01E55BE8, 0x01E55BE8, "a0778052", "e0808052", "caution_getter_2", "mov w0, #0x3bd -> mov w0, #0x407"),
    ("HS10-get-3", 0x01E55C70, 0x01E55C70, "a0778052", "e0808052", "caution_getter_3", "mov w0, #0x3bd -> mov w0, #0x407"),
    ("HS10-get-4", 0x01E55CC0, 0x01E55CC0, "a0778052", "e0808052", "caution_getter_4", "mov w0, #0x3bd -> mov w0, #0x407"),
    ("HS10-get-5", 0x01E55CFC, 0x01E55CFC, "a1778052", "e1808052", "caution_getter_5", "mov w1, #0x3bd -> mov w1, #0x407"),
    ("HS10-get-6", 0x01E55D54, 0x01E55D54, "a0778052", "e0808052", "caution_getter_6", "mov w0, #0x3bd -> mov w0, #0x407"),
    ("HS10-get-7", 0x01E55DA4, 0x01E55DA4, "a0778052", "e0808052", "caution_getter_7", "mov w0, #0x3bd -> mov w0, #0x407"),
    ("HS10-get-8", 0x01E55DE0, 0x01E55DE0, "a1778052", "e1808052", "caution_getter_8", "mov w1, #0x3bd -> mov w1, #0x407"),
    ("HS10-opt-top", 0x020550D4, 0x020550D4, "a5778052", "e5808052", "fileformat_row_init_wrapper", "mov w5, #0x3bd -> mov w5, #0x407"),
] + [
    (f"HS10-opt-{i:02d}", va, va, "a3778052", "e3808052", "fileformat_rows_init", "mov w3, #0x3bd -> mov w3, #0x407")
    for i, va in enumerate(HS10BIT_OPROW_OFFS, 1)
]

HS10BIT_GUARDS = [
    (0x00000000, 0x00000000, 16, "7f454c46020101030000000000000000", "ELF64 header magic"),
    (0x01CCC490, 0x01CCC490, 16, "93ff2b94e00313aa066c2a94ffd20271", "RecSettingSelect 0xb4 pre-guard"),
    (0x01CDB4F4, 0x01CDB4F4, 16, "7ac32b94e00313aaed2f2a94dfd20271", "FileFormatSelect 0xb4 pre-guard"),
    (0x01E55B64, 0x01E55B64,  8, "9f120071a14e8052", "caution_getter_1 pre-guard"),
    (0x01E55BE0, 0x01E55BE0,  8, "5a7d2b94ddffff17", "caution_getter_2 pre-guard"),
    (0x01E55C68, 0x01E55C68,  8, "e080805241000054", "caution_getter_3 pre-guard"),
    (0x01E55CB8, 0x01E55CB8,  8, "e080805241000054", "caution_getter_4 pre-guard"),
    (0x01E55CF4, 0x01E55CF4,  8, "972e31949f120071", "caution_getter_5 pre-guard"),
    (0x01E55D4C, 0x01E55D4C,  8, "e080805241000054", "caution_getter_6 pre-guard"),
    (0x01E55D9C, 0x01E55D9C,  8, "e080805241000054", "caution_getter_7 pre-guard"),
    (0x01E55DD8, 0x01E55DD8,  8, "5e2e31949f120071", "caution_getter_8 pre-guard"),
    (0x0205496C, 0x0205496C, 16, "42c03291e40314aa62b200f9e20316aa", "fileformat_rows_init pre-guard"),
    (0x02054ED0, 0x02054ED0, 16, "0196f597e03a01d0003843f901400091", "fileformat_rows_init post-guard"),
    (0x020550C0, 0x020550C0, 16, "fd7bbea9fd030091f30b00f9f30300aa", "fileformat_row_init_wrapper pre-guard"),
    (0x020550D8, 0x020550D8, 16, "a0fdff97e00313aaf30b40f9fd7bc2a8", "fileformat_row_init_wrapper post-guard"),
]

SPECS = {
    "hs10bit_fx30_v1": {
        "prefix": "HS",
        "title": "FX30 6.01 XAVC HS 4:2:2 10bit caution suppression (0x3bd -> 0x407)",
        "timing_note": "Takes effect immediately in RAM (live in appFw.so memory; cold boot reverts to stock).",
        "caution_ids": {"old": "0x3bd", "new_no_caution": "0x407"},
        "patches": HS10BIT_PATCHES,
        "guards": HS10BIT_GUARDS,
    },
    "ntscpal_fx30_v1": {
        "prefix": "NP",
        "title": "FX30 6.01 NTSC/PAL boot caution suppression (0x300/0x308)",
        "timing_note": "Applies to warm standby/resume cycles only (not cold boot). Cold boot runs rep_boot_controller::init before USB upload.",
        "caution_ids": {"ntsc": "0x300", "pal": "0x308", "no_caution": "0x407"},
        "patches": NTSCPAL_PATCHES,
        "guards": NTSCPAL_GUARDS,
    },
}


def fmt_c_bytes(data: bytes) -> str:
    return "{ " + ", ".join(f"0x{b:02x}" for b in data) + " }"


def verify_layout_and_binary(design_name: str, appfw_path: Path | None) -> None:
    spec = SPECS[design_name]
    patch_spans = [(foff, foff + 4, pid) for pid, _va, foff, _o, _n, _fn, _note in spec["patches"]]
    for i, (s1, e1, n1) in enumerate(patch_spans):
        for s2, e2, n2 in patch_spans[i + 1:]:
            if s1 < e2 and s2 < e1:
                raise SystemExit(f"{design_name}: overlapping patches {n1} and {n2}")
    for va, foff, ln, exp_hex, note in spec["guards"]:
        if len(bytes.fromhex(exp_hex)) != ln:
            raise SystemExit(f"{design_name}: guard length mismatch for {note}")
        for s1, e1, n1 in patch_spans:
            if s1 < foff + ln and foff < e1:
                raise SystemExit(f"{design_name}: guard {note} overlaps patch {n1}")

    if appfw_path is None:
        return
    raw = appfw_path.read_bytes()
    sha = hashlib.sha256(raw).hexdigest()
    if sha != APPFW_SHA256:
        raise SystemExit(f"appFw.so SHA-256 mismatch: {sha} != {APPFW_SHA256}")
    for va, foff, ln, exp_hex, note in spec["guards"]:
        got = raw[foff:foff + ln].hex()
        if got != exp_hex:
            raise SystemExit(f"{design_name} guard mismatch @ {foff:#x} ({note}): {got} != {exp_hex}")
    for pid, va, foff, old_hex, _new_hex, _fn, _note in spec["patches"]:
        got = raw[foff:foff + 4].hex()
        if got != old_hex:
            raise SystemExit(f"{design_name} old bytes mismatch @ {foff:#x} ({pid}): {got} != {old_hex}")


def write_design(design_name: str) -> str:
    spec = SPECS[design_name]
    design = {
        "schema_version": 1,
        "design": design_name,
        "build": "fx30_601",
        "camera": "ILME-FX30 (FX30), firmware 6.01",
        "title": spec["title"],
        "status": "OFFLINE-EMULATED ONLY — not yet tested on physical hardware",
        "timing_note": spec["timing_note"],
        "target_library": "appFw.so",
        "persistent_writes": False,
        "caution_ids": spec["caution_ids"],
        "artifact_sha256": {"appFw.so": APPFW_SHA256},
        "patches": [
            {
                "id": pid,
                "binary": "appFw.so",
                "kind": "code" if va < RODATA_START else "rodata",
                "function": fn,
                "file_off": f"0x{foff:x}",
                "va": f"0x{va:x}",
                "old": old_hex,
                "new": new_hex,
                "code": va < RODATA_START,
                "note": note,
            }
            for pid, va, foff, old_hex, new_hex, fn, note in spec["patches"]
        ],
        "guards": [
            {
                "binary": "appFw.so",
                "file_off": f"0x{foff:x}",
                "va": f"0x{va:x}",
                "len": ln,
                "expected": exp_hex,
                "note": note,
            }
            for va, foff, ln, exp_hex, note in spec["guards"]
        ],
    }
    txt = json.dumps(design, indent=1) + "\n"
    DESIGNS_DIR.mkdir(parents=True, exist_ok=True)
    (DESIGNS_DIR / f"{design_name}.json").write_text(txt, encoding="utf8")
    (HERE / f"{design_name}.json").write_text(txt, encoding="utf8")
    build_id = hashlib.sha256(txt.encode("utf8")).hexdigest()[:32]

    s0_entries = [
        f"    {{ 0x{va:x}, {ln}, 0, {fmt_c_bytes(bytes.fromhex(exp_hex))}, {{ 0 }} }}, /* guard: {note} */"
        for va, foff, ln, exp_hex, note in spec["guards"]
    ] + [
        f"    {{ 0x{va:x}, 4, 1, {fmt_c_bytes(bytes.fromhex(old_hex))}, {fmt_c_bytes(bytes.fromhex(new_hex))} }}, /* {pid} */"
        for pid, va, foff, old_hex, new_hex, _, _ in spec["patches"]
    ]

    pb_max = max(64, len(s0_entries) + 8)
    hdr = "\n".join([
        "/* Generated by contrib/fx30/suppress_popups/build_suppress_popups_fx30.py. Do not edit. */",
        f"/* appFw.so {APPFW_SHA256[:16]}... (ILME-FX30 / FX30, firmware 6.01). */",
        f'#define PB_DESIGN "{design_name}"',
        '#define PB_LIB "appFw.so"',
        f'#define PB_BUILD_ID "{build_id}"',
        f"#define PB_N_S0 {len(s0_entries)}",
        "#define PB_N_DS 0",
        "#define PB_N_PTR 0",
        "#define PB_N_TREE 0",
        "#define PB_BLOCK_BYTES 0",
        f"#define PB_MAX {pb_max}",
        "static const struct pb_site pb_s0[PB_N_S0] = {",
        *s0_entries,
        "};",
        "static const struct pb_site pb_ds[1] = { { 0 } };",
        "static const u32 pb_ds_foff[1] = { 0 };",
        "static const struct pb_ptr pb_ptr[1] = { { 0 } };",
        "static const struct pb_treev pb_trees[1] = { { 0 } };",
        "static const u8 pb_block[1] = { 0 };",
        "",
    ])
    (HERE / f"expected_pb_{design_name}.h").write_text(hdr, encoding="utf8")
    return build_id


def compile_libs(design_name: str, build_id: str) -> None:
    prefix = SPECS[design_name]["prefix"]
    base_flags = [
        sys.executable, "-m", "ziglang", "cc", "-target", "aarch64-linux-gnu",
        "-std=gnu11", "-O1", "-Wall", "-Wextra", "-Werror", "-fPIC", "-shared",
        "-nostdlib", "-ffreestanding", "-fno-stack-protector", "-fno-builtin",
        "-fno-asynchronous-unwind-tables", "-Wl,-soname,libJit.so",
        "-Wl,--no-undefined", "-Wl,-z,now", "-g0", "-s", "-Wl,-z,max-page-size=4096",
    ]
    for lvl in (36, 37, 38):
        out_so = CT6 / "helper_fx30" / f"libJit_fx30_{prefix}{lvl}.so"
        subprocess.run(
            base_flags + [
                f"-DLEVEL={lvl}",
                f'-DPB_H="expected_pb_{design_name}.h"',
                f'-DPB_BUILD_ID="{build_id}"',
                "-I", str(HERE),
                str(PB_C),
                "-o", str(out_so),
            ],
            check=True,
        )
        sha = hashlib.sha256(out_so.read_bytes()).hexdigest()
        print(f"{design_name} {prefix}{lvl} size={out_so.stat().st_size} sha={sha}")


def main() -> int:
    ap = argparse.ArgumentParser(description="Build hs10bit_fx30_v1 and ntscpal_fx30_v1 designs and .so helpers.")
    ap.add_argument("--appfw", type=Path, default=None, help="Optional FX30 6.01 appFw.so path for verification")
    ap.add_argument("--compile", action="store_true", help="Compile libJit_fx30_{HS,NP}{36,37,38}.so via ziglang")
    args = ap.parse_args()

    appfw_path = args.appfw or (Path(os.environ["FX30_APPFW"]) if os.environ.get("FX30_APPFW") else None)
    for design_name in SPECS:
        verify_layout_and_binary(design_name, appfw_path)
        build_id = write_design(design_name)
        print(f"wrote {design_name} build_id={build_id}")
        if args.compile:
            compile_libs(design_name, build_id)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
