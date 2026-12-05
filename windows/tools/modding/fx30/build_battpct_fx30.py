#!/usr/bin/env python3
"""Generate battpct_fx30_v1 design JSON and PB_H C header for FX30 6.01.

Restores third-party battery percentage display and skips non-blocking third-party
battery caution prompts (#0x3c3) in appFw.so PT_LOAD[0] (volatile RAM only,
offline-emulated only).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
DESIGN_OUT = ROOT / "windows/tools/modding/designs/battpct_fx30_v1.json"
HEADER_OUT = ROOT / "windows/tools/camera_tests/CT6_memory_read_check/helper/expected_pb_battpct_fx30_v1.h"

APPFW_SHA256 = "72d9136ff0ace1a10220f3da354fb61b1b8aa61236b62f5a42d5cbe4afb24883"

PATCHES = [
    ("PCT-using-1", 0x026C3018, "80924039", "00008052", "translator_battery_using::translate", "percentage_display: ldrb w0, [x20, #0x24] -> mov w0, #0"),
    ("PCT-sub-1",   0x026C32B4, "81924039", "01008052", "translator_battery_sub::translate",   "percentage_display: ldrb w1, [x20, #0x24] -> mov w1, #0"),
    ("CTN-using",   0x01D29258, "00004039", "20008052", "0x1d2922c", "using battery caution: ldrb w0, [x0] -> mov w0, #1"),
    ("CTN-sub",     0x01D292CC, "00004039", "20008052", "0x1d292a0", "secondary battery caution: ldrb w0, [x0] -> mov w0, #1"),
    ("CTN-start-A", 0x02324B18, "16004039", "36008052", "0x2324af8", "startup caution path A: ldrb w22, [x0] -> mov w22, #1"),
    ("CTN-start-B", 0x02324F74, "1a004039", "3a008052", "0x2324f50", "startup caution path B: ldrb w26, [x0] -> mov w26, #1"),
]

GUARDS = [
    (0x0000000, 16, "7f454c46020101030000000000000000", "ELF64 header magic"),
    (0x1D29234, 16, "f35301a9b3830091f40300aae00313aa", "using battery caution pre-site guard"),
    (0x1D292A8, 16, "f35301a9b3830091f40300aae00313aa", "secondary battery caution pre-site guard"),
    (0x2324AF8, 16, "e00315aa12f41d94815b189416004039", "startup caution path A pre-site guard"),
    (0x2324F54, 16, "fccfff35fbf21d946a5a18941a004039", "startup caution path B pre-site guard"),
    (0x26C2FE8, 16, "8c01005400008052811240b9603a0139", "translator_battery_using pre-site guard"),
    (0x26C32A0, 16, "3f00007180f240396036013900008052", "translator_battery_sub pre-site guard"),
]


def verify_against_appfw(appfw_path: Path) -> None:
    raw = appfw_path.read_bytes()
    sha = hashlib.sha256(raw).hexdigest()
    if sha != APPFW_SHA256:
        raise SystemExit(f"appFw.so SHA-256 mismatch: got {sha}, expected {APPFW_SHA256}")
    for goff, glen, ghex, note in GUARDS:
        gexp = bytes.fromhex(ghex)
        for pid, poff, old_hex, _, _, _ in PATCHES:
            plen = len(bytes.fromhex(old_hex))
            if goff < poff + plen and poff < goff + glen:
                raise SystemExit(f"Guard 0x{goff:x} ({note}) overlaps patch {pid} 0x{poff:x}")
        actual = raw[goff:goff + glen]
        if actual != gexp:
            raise SystemExit(f"Guard mismatch at 0x{goff:x} ({note}): got {actual.hex()}, expected {ghex}")
    for pid, poff, old_hex, _, _, note in PATCHES:
        oexp = bytes.fromhex(old_hex)
        actual_site = raw[poff:poff + len(oexp)]
        if actual_site != oexp:
            raise SystemExit(f"Site mismatch for {pid} at 0x{poff:x} ({note}): got {actual_site.hex()}, expected {old_hex}")


def fmt_c_bytes(data: bytes) -> str:
    padded = list(data) + [0] * (16 - len(data))
    return "{ " + ", ".join(f"0x{b:02x}" for b in padded) + " }"


def write_outputs() -> None:
    design = {
        "schema_version": 1,
        "design": "battpct_fx30_v1",
        "build": "fx30_601",
        "camera": "ILME-FX30 6.01",
        "title": "Third-party battery percentage display and caution skip (volatile RAM)",
        "status": "OFFLINE-EMULATED ONLY — NOT YET RUN ON PHYSICAL HARDWARE",
        "target_library": "appFw.so",
        "persistent_writes": False,
        "artifact_sha256": {
            "appFw.so": APPFW_SHA256,
        },
        "patches": [
            {
                "id": pid,
                "binary": "appFw.so",
                "kind": "code",
                "function": fn,
                "file_off": f"0x{off:x}",
                "va": f"0x{off:x}",
                "length": len(bytes.fromhex(old_hex)),
                "old": old_hex,
                "new": new_hex,
                "note": note,
            }
            for pid, off, old_hex, new_hex, fn, note in PATCHES
        ],
        "guards": [
            {
                "binary": "appFw.so",
                "file_off": f"0x{off:x}",
                "va": f"0x{off:x}",
                "length": length,
                "bytes": ghex,
                "note": note,
            }
            for off, length, ghex, note in GUARDS
        ],
    }
    DESIGN_OUT.parent.mkdir(parents=True, exist_ok=True)
    DESIGN_OUT.write_text(json.dumps(design, indent=1) + "\n", encoding="utf8")

    s0_entries = [
        f'    {{ 0x{off:x}, {length}, 0, {fmt_c_bytes(bytes.fromhex(ghex))}, {fmt_c_bytes(b"")} }}, /* {note} */'
        for off, length, ghex, note in GUARDS
    ] + [
        f'    {{ 0x{off:x}, {len(bytes.fromhex(old_hex))}, 1, {fmt_c_bytes(bytes.fromhex(old_hex))}, {fmt_c_bytes(bytes.fromhex(new_hex))} }}, /* {pid} */'
        for pid, off, old_hex, new_hex, _, _ in PATCHES
    ]

    header = "\n".join([
        "/* Generated by windows/tools/modding/fx30/build_battpct_fx30.py. Do not edit. */",
        f"/* appFw.so {APPFW_SHA256[:16]}... (FX30 6.01). */",
        '#define PB_DESIGN "battpct_fx30_v1"',
        '#define PB_LIB "appFw.so"',
        f"#define PB_N_S0 {len(s0_entries)}",
        "#define PB_N_DS 0",
        "#define PB_N_PTR 0",
        "#define PB_N_TREE 0",
        "#define PB_BLOCK_BYTES 0",
        "#define PB_MAX 32",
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
    HEADER_OUT.write_text(header, encoding="utf8")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--appfw", type=Path, default=Path(os.environ["FX30_APPFW"]) if "FX30_APPFW" in os.environ else None)
    args = ap.parse_args()
    if args.appfw is not None:
        verify_against_appfw(args.appfw)
    write_outputs()
    print(f"Wrote {DESIGN_OUT} and {HEADER_OUT} ({len(PATCHES)} patches, {len(GUARDS)} guards)")


if __name__ == "__main__":
    main()
