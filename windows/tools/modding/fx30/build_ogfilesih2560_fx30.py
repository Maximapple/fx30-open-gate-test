#!/usr/bin/env python3
"""Build ogfilesih2560_fx30_v1 design JSON and MP_H C header for Sony FX30 6.01.

OFFLINE-EMULATED ONLY — NOT YET RUN ON PHYSICAL HARDWARE.

Adds XAVC S-I 4K (3840x2560 HEVC 4:2:2 10-bit All-I via dormant 100901/101000 profiles
and MP4 hvc1 track switch, layered on top of L19 ogfile2560_hs_s_fx30_v2) for FX30 6.01.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import struct
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
DESIGNS_DIR = ROOT / "windows/tools/modding/designs"
DESIGN_OUT = DESIGNS_DIR / "ogfilesih2560_fx30_v1.json"
HEADER_OUT = ROOT / "windows/tools/camera_tests/CT6_memory_read_check/helper/expected_mp_ogfilesih2560_fx30_v1.h"

AVCAM_SHA256 = "35a17d2db0131a1c2a83f29a11722b69924ea70eae801ff69d343cecddded8a3"
LIBMPR_SHA256 = "2ba4e927c2f9eef19802c46adbce8de3902536af300a9827b22356658924e9ce"
AVCAM_VA_BASE = 0xFFFFFFC001000000

DESCS = [
    (113, 105205, 100901, "25p", "quality class 13", 0x3966E8, 8),
    (114, 105206, 101000, "23.98p", "quality class 14", 0x396778, 8),
    (116, 105208, 100901, "25p", "quality class 18", 0x396898, 7),
    (117, 105209, 101000, "23.98p", "quality class 19", 0x396928, 7),
]

PROFILES = [
    (100901, "25p", 0x3C7DE8),
    (101000, "23.98p", 0x3C7EE8),
]


def _fmt_c_bytes(data: bytes) -> str:
    arr = list(data) + [0] * (16 - len(data))
    return "{ " + ", ".join(f"0x{b:02x}" for b in arr) + " }"


def _build_entries():
    av_patches = []
    av_guards = []
    lm_patches = []
    lm_guards = []

    # libmpr.so row 9 (XAVC S-I 4K) & MP4 track config case table entry (row 9: 0x76 -> 0x6c -> row 7 hvc1 3840x2560)
    lm_guards.append((0x0, 16, "7f454c46020101030000000000000000", "libmpr ELF64 header magic"))
    lm_guards.append((0x2CB208, 8, "0100000000000000", "g_videoParamComb row 9 pre-guard"))
    lm_patches.append(("L1-comb", 0x2CB210, "00000000000f7008", "01000000000f000a",
                       "g_videoParamComb row 9 (XAVC S-I 4K): codec 0->1 (HEVC, encoder 0xf), 3840x2160->3840x2560"))
    lm_guards.append((0x2CB218, 8, "0100000001000000", "g_videoParamComb row 9 post-guard (intra/chroma/depth)"))
    lm_guards.append((0x2D32B8, 8, "0010171c5e656c71", "MP4 track config case table rows 1..8 guard"))
    lm_patches.append(("L5-track", 0x2D32C0, "7679", "6c79",
                       "MP4 track config 0x21fef0 row 9 case 0x76 (avc1) -> 0x6c (row 7 hvc1 4:2:2 10-bit 3840x2560)"))
    lm_guards.append((0x2D32C2, 6, "077c00000000", "MP4 track config case table post-guard"))

    # av-cam.bin descriptors
    for idx, key, pkey, rate, qcls, base, old_f3c in DESCS:
        av_patches.append(("A1-desc", base + 0x00, "18000000", "0e000000",
                           f"descriptor #{idx} (XAVC S-I 4K, {rate}, {qcls}, key {key}): format +0x00 0x18 -> 0xe (HEVC_MP4)"))
        old_key_blk = struct.pack("<IIII", 0, key, 0xFFFFFFFF, 0).hex()
        new_key_blk = struct.pack("<IIII", 1, pkey, 0xFFFFFFFF, 1).hex()
        av_patches.append(("A1-desc", base + 0x24, old_key_blk, new_key_blk,
                           f"descriptor #{idx} (key {key}): +0x24 0->1, key +0x28 {key}->{pkey}, +0x30 0->1"))
        av_patches.append(("A1-desc", base + 0x3C, struct.pack("<I", old_f3c).hex(), "06000000",
                           f"descriptor #{idx} (key {key}): +0x3c {old_f3c} -> 6"))
        av_guards.append((base + 0x40, 16, "0a0000000a0000000a0000000a000000",
                          f"descriptor #{idx} fixed fields +0x40..+0x4f guard"))
        av_patches.append(("A1-desc", base + 0x78,
                           "020000000000000f7008010201000004",
                           "020001000000000f000a010202010004",
                           f"descriptor #{idx} (key {key}): EncCdMode +0x7a 0->1, raster +0x7e 3840x2560, CodecType 2 (HEVC), PredMode 1 (I-only)"))

    # av-cam.bin dormant HEVC profiles
    for pkey, rate, pbase in PROFILES:
        av_guards.append((pbase + 0x20, 4, struct.pack("<I", pkey).hex(),
                          f"dormant profile {pkey} ({rate}) key guard"))
        av_patches.append(("A2-profile", pbase + 0x04, "8016a80c", "000f000a",
                           f"profile key {pkey} ({rate}): raster +0x04 5760x3240 -> 3840x2560"))
        av_patches.append(("A2-profile", pbase + 0x34, "80160000a80c0000", "000f0000000a0000",
                           f"profile key {pkey} ({rate}): raster +0x34 -> 3840x2560"))
        av_patches.append(("A2-profile", pbase + 0x4C, "c021", "8016",
                           f"profile key {pkey} ({rate}): +0x4c 8640 -> 5760 (1.5 x width)"))
        av_patches.append(("A2-profile", pbase + 0x56, "6006", "0005",
                           f"profile key {pkey} ({rate}): core-0 rows +0x56 1632 -> 1280"))
        av_patches.append(("A2-profile", pbase + 0x8A, "8016a80c", "000f000a",
                           f"profile key {pkey} ({rate}): raster +0x8a -> 3840x2560"))
        av_patches.append(("A2-gop", pbase + 0x97, "0318001800", "0101000100",
                           f"profile key {pkey} ({rate}): MParam 3->1, N/NdParam 24->1 (All-I GOP)"))

    return av_patches, av_guards, lm_patches, lm_guards


def verify(av_path: Path | None, lm_path: Path | None, av_patches, av_guards, lm_patches, lm_guards) -> None:
    if av_path is not None:
        av = av_path.read_bytes()
        sha = hashlib.sha256(av).hexdigest()
        if sha != AVCAM_SHA256:
            raise SystemExit(f"av-cam.bin SHA-256 mismatch: {sha} != {AVCAM_SHA256}")
        for off, length, hx, note in av_guards:
            if av[off:off + length] != bytes.fromhex(hx):
                raise SystemExit(f"av-cam guard mismatch at {off:#x} ({note}): got {av[off:off+length].hex()}")
        for _, off, old_h, _, note in av_patches:
            b = bytes.fromhex(old_h)
            if av[off:off + len(b)] != b:
                raise SystemExit(f"av-cam site mismatch at {off:#x} ({note}): got {av[off:off+len(b)].hex()}")

    if lm_path is not None:
        lm = lm_path.read_bytes()
        sha = hashlib.sha256(lm).hexdigest()
        if sha != LIBMPR_SHA256:
            raise SystemExit(f"libmpr.so SHA-256 mismatch: {sha} != {LIBMPR_SHA256}")
        for off, length, hx, note in lm_guards:
            if lm[off:off + length] != bytes.fromhex(hx):
                raise SystemExit(f"libmpr guard mismatch at {off:#x} ({note}): got {lm[off:off+length].hex()}")
        for _, off, old_h, _, note in lm_patches:
            b = bytes.fromhex(old_h)
            if lm[off:off + len(b)] != b:
                raise SystemExit(f"libmpr site mismatch at {off:#x} ({note}): got {lm[off:off+len(b)].hex()}")


def write_outputs(av_patches, av_guards, lm_patches, lm_guards) -> None:
    patches_json = []
    for kind, off, old_h, new_h, note in lm_patches:
        patches_json.append({
            "binary": "libmpr.so",
            "kind": kind,
            "file_off": hex(off),
            "va": hex(off),
            "old": old_h,
            "new": new_h,
            "note": note,
            "code": False,
        })
    for kind, off, old_h, new_h, note in av_patches:
        patches_json.append({
            "binary": "av-cam.bin",
            "kind": kind,
            "file_off": hex(off),
            "va": hex(AVCAM_VA_BASE + off),
            "old": old_h,
            "new": new_h,
            "note": note,
            "code": False,
        })

    guards_json = [
        {"binary": "libmpr.so", "file_off": hex(off), "va": hex(off), "len": l, "bytes": hx, "note": note}
        for off, l, hx, note in lm_guards
    ] + [
        {"binary": "av-cam.bin", "file_off": hex(off), "va": hex(AVCAM_VA_BASE + off), "len": l, "bytes": hx, "note": note}
        for off, l, hx, note in av_guards
    ]

    design = {
        "schema_version": 1,
        "design": "ogfilesih2560_fx30_v1",
        "build": "fx30_601",
        "camera": "ILME-FX30 (FX30), firmware 6.01",
        "status": "OFFLINE-EMULATED ONLY — NOT YET RUN ON PHYSICAL HARDWARE",
        "persistent_writes": False,
        "after": "ogfile2560_hs_s_fx30_v2",
        "artifact_sha256": {"av-cam.bin": AVCAM_SHA256, "libmpr.so": LIBMPR_SHA256},
        "descriptors": [
            {"descriptor": idx, "rate": rate, "quality_class": qcls, "orig_key": key, "profile_key": pkey}
            for idx, key, pkey, rate, qcls, _, _ in DESCS
        ],
        "patches": patches_json,
        "guards": guards_json,
    }
    DESIGN_OUT.parent.mkdir(parents=True, exist_ok=True)
    DESIGN_OUT.write_text(json.dumps(design, indent=1) + "\n", encoding="utf8")

    av_entries = sorted(
        [(off, len(bytes.fromhex(hx)), 0, bytes.fromhex(hx), b"") for off, _, hx, _ in av_guards] +
        [(off, len(bytes.fromhex(o)), 1, bytes.fromhex(o), bytes.fromhex(n)) for _, off, o, n, _ in av_patches],
        key=lambda x: x[0],
    )
    lm_entries = sorted(
        [(off, len(bytes.fromhex(hx)), 0, bytes.fromhex(hx), b"") for off, _, hx, _ in lm_guards] +
        [(off, len(bytes.fromhex(o)), 1, bytes.fromhex(o), bytes.fromhex(n)) for _, off, o, n, _ in lm_patches],
        key=lambda x: x[0],
    )
    av_min = min(e[0] for e in av_entries) & ~0xFFF
    av_max = (max(e[0] + e[1] for e in av_entries) + 0xFFF) & ~0xFFF
    max_entries = max(len(av_entries), len(lm_entries)) + 4

    lines = [
        "/* Generated by windows/tools/modding/fx30/build_ogfilesih2560_fx30.py. Do not edit. */",
        f"/* av-cam.bin {AVCAM_SHA256[:16]}..., libmpr.so {LIBMPR_SHA256[:16]}... (ILME-FX30 6.01). */",
        '#define MP_DESIGN "ogfilesih2560_fx30_v1"',
        f"#define MP_AV_FIRST 0x{av_min:x}UL",
        f"#define MP_AV_BYTES 0x{av_max - av_min:x}UL",
        f"#define MP_MAX {max_entries}",
        "struct mp_site { u32 off; u8 len; u8 kind; u8 stock[16]; u8 changed[16]; };",
        "static const struct mp_site mp_av[] = {",
        *[f"    {{ 0x{o:x}, {l}, {k}, {_fmt_c_bytes(s)}, {_fmt_c_bytes(c)} }}," for o, l, k, s, c in av_entries],
        "};",
        "static const struct mp_site mp_lm[] = {",
        *[f"    {{ 0x{o:x}, {l}, {k}, {_fmt_c_bytes(s)}, {_fmt_c_bytes(c)} }}," for o, l, k, s, c in lm_entries],
        "};",
        "",
    ]
    HEADER_OUT.write_text("\n".join(lines), encoding="utf8")


def main() -> None:
    ap = argparse.ArgumentParser()
    fw = Path(os.environ["FX30_FW"]) if "FX30_FW" in os.environ else None
    default_av = Path(os.environ["FX30_AVCAM"]) if "FX30_AVCAM" in os.environ else (
        fw / "nflasha3_unpacked/av-cam.bin" if fw and (fw / "nflasha3_unpacked/av-cam.bin").is_file() else None
    )
    default_lm = Path(os.environ["FX30_LIBMPR"]) if "FX30_LIBMPR" in os.environ else (
        fw / "nflasha15_unpacked/lib/libmpr.so" if fw and (fw / "nflasha15_unpacked/lib/libmpr.so").is_file() else None
    )
    ap.add_argument("--avcam", type=Path, default=default_av)
    ap.add_argument("--libmpr", type=Path, default=default_lm)
    args = ap.parse_args()
    av_p, av_g, lm_p, lm_g = _build_entries()
    verify(args.avcam, args.libmpr, av_p, av_g, lm_p, lm_g)
    write_outputs(av_p, av_g, lm_p, lm_g)
    print(f"Wrote {DESIGN_OUT} and {HEADER_OUT} (av={len(av_p)}+{len(av_g)}, lm={len(lm_p)}+{len(lm_g)})")


if __name__ == "__main__":
    main()
