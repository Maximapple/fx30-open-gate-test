"""Generate verified 4-byte-aligned FX30 6.01 HDMI 3:2 & Cinema OSD designs (offline-emulated only).

Outputs:
  - windows/tools/modding/designs/hdmi32_fx30_v1.json (m43 check, m44 apply, m45 putback)
  - windows/tools/modding/designs/hdmi32_pro_fx30_v1.json (m46 check, m47 apply, m48 putback)
  - windows/tools/camera_tests/CT6_memory_read_check/helper/expected_words_hdmi32_fx30_v1.h
  - windows/tools/camera_tests/CT6_memory_read_check/helper/expected_words_hdmi32_pro_fx30_v1.h

Status: OFFLINE-EMULATED ONLY -- NOT YET RUN ON PHYSICAL HARDWARE.
100% volatile RAM-only (zero flash/NVRAM writes).
"""
import argparse
import hashlib
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

from capstone import Cs, CS_ARCH_ARM, CS_MODE_THUMB

CP_BASE = 0x108000
CP_SHA256 = "2877ba56332e9157bfea7610b2ac8561e6edfbea9c26ff8bafa0531f8fe3a247"
DRV_GLOBAL = 0x013BD898  # sensor control (0x13bd364) + 0x534: current drive mode ID (0x820/0x880/0x890/0x8c0/0x8d0, 0x28xx)
PRO_CAVE_WINDOW = (0x00B797D0, 0x00B79940)  # strictly inside executable .text dead-zero tail (< 0xb7a000 .rodata)
PRO_PRE_GUARD = 0x00B797C0

REPO = Path(__file__).resolve().parents[4]
DESIGNS_DIR = REPO / "windows/tools/modding/designs"
HELPER_DIR = REPO / "windows/tools/camera_tests/CT6_memory_read_check/helper"
MD = Cs(CS_ARCH_ARM, CS_MODE_THUMB)


def default_cpapp() -> Path:
    for var in ("FX30_CPAPP_B", "FX30_CPAPP"):
        env = os.environ.get(var)
        if env:
            return Path(env)
    p1 = REPO / "windows/work/extracted/fx30_601/0700_part_image/dev/nflasha8/cpapp-b.bin"
    if p1.is_file():
        return p1
    return REPO / "windows/work/extracted/fx30_601/0700_part_image/dev/nflasha8_unpacked/cpapp-b.bin"


def find_zig_cc():
    r = subprocess.run([sys.executable, "-c", "import ziglang"], capture_output=True)
    if r.returncode == 0:
        return [sys.executable, "-m", "ziglang", "cc"]
    pz = Path(sys.executable).resolve().parent / "python-zig"
    if pz.is_file():
        return [str(pz), "cc"]
    for name in ("python-zig", "zig"):
        exe = shutil.which(name)
        if exe:
            return [exe, "cc"]
    raise RuntimeError("No zig / python-zig compiler found")


def hx(b: bytes) -> str:
    return ", ".join(f"0x{x:02x}" for x in b)


def disasm_list(code: bytes, addr: int):
    return [(i.address, i.bytes, i.mnemonic, i.op_str) for i in MD.disasm(code, addr)]


def assert_disasm_full(code: bytes, addr: int, expected_mnemonics=None):
    insns = disasm_list(code, addr)
    covered = sum(len(b) for _, b, _, _ in insns)
    assert covered == len(code), f"disassembly incomplete at {addr:#x}: {covered}/{len(code)}"
    if expected_mnemonics is not None:
        got = [f"{m} {o}".strip() for _, _, m, o in insns]
        assert got == expected_mnemonics, f"at {addr:#x}: got {got}, expected {expected_mnemonics}"
    return insns


def encode_thumb_b(pc_addr: int, target: int) -> bytes:
    diff = target - (pc_addr + 4)
    assert diff % 2 == 0 and -2048 <= diff <= 2046, f"b out of range: {pc_addr:#x} -> {target:#x}"
    return struct.pack("<H", 0xE000 | ((diff >> 1) & 0x7FF))


def encode_thumb_bcc(pc_addr: int, cond: int, target: int) -> bytes:
    diff = target - (pc_addr + 4)
    assert diff % 2 == 0 and -256 <= diff <= 254, f"bcc out of range: {pc_addr:#x} -> {target:#x}"
    return struct.pack("<H", 0xD000 | (cond << 8) | ((diff >> 1) & 0xFF))


def encode_thumb2_branch(pc_addr: int, target: int, link: bool) -> bytes:
    diff = target - (pc_addr + 4)
    assert diff % 2 == 0 and -(1 << 24) <= diff < (1 << 24), f"b/bl out of range: {pc_addr:#x} -> {target:#x}"
    s = (diff >> 24) & 1
    i1 = (diff >> 23) & 1
    i2 = (diff >> 22) & 1
    j1 = (~(i1 ^ s)) & 1
    j2 = (~(i2 ^ s)) & 1
    imm10 = (diff >> 12) & 0x3FF
    imm11 = (diff >> 1) & 0x7FF
    hw1 = 0xF000 | (s << 10) | imm10
    hw2 = (0xD000 if link else 0x9000) | (j1 << 13) | (j2 << 11) | imm11
    return struct.pack("<HH", hw1, hw2)


def encode_thumb2_b_w(pc_addr: int, target: int) -> bytes:
    return encode_thumb2_branch(pc_addr, target, link=False)


def encode_thumb2_bl(pc_addr: int, target: int) -> bytes:
    return encode_thumb2_branch(pc_addr, target, link=True)


def check_no_straddling_32bit(code: bytes, base_addr: int):
    for addr, b, mnem, op in disasm_list(code, base_addr):
        if len(b) == 4:
            assert addr % 4 == 0, f"32-bit Thumb-2 '{mnem} {op}' at {addr:#x} crosses 4-byte boundary"


def _read_cstr(blob: bytes, start: int) -> str:
    end = blob.find(b"\x00", start)
    assert end >= start and end - start < 256, f"unterminated cstr at {start:#x}"
    return blob[start:end].decode("ascii", "ignore")


def assemble_thumb2(zig_cc, asm_src: str, base_addr: int, syms: dict) -> tuple:
    with tempfile.TemporaryDirectory() as td:
        td_p = Path(td)
        s_path = td_p / "cave.S"
        ld_path = td_p / "cave.ld"
        elf_path = td_p / "cave.elf"
        s_path.write_text(asm_src, encoding="ascii")
        ld_lines = [f"{k} = {v:#x};" for k, v in syms.items()]
        ld_lines.append(f"SECTIONS {{ . = {base_addr:#x}; .text : {{ *(.text*) }} }}")
        ld_path.write_text("\n".join(ld_lines) + "\n", encoding="ascii")
        subprocess.run(
            zig_cc
            + [
                "-target",
                "arm-linux-gnueabihf",
                "-mthumb",
                "-mcpu=cortex_a9",
                "-mfpu=vfpv3-d16",
                "-nostdlib",
                f"-Wl,-T,{ld_path}",
                "-Wl,-e,0",
                str(s_path),
                "-o",
                str(elf_path),
            ],
            check=True,
        )
        elf = elf_path.read_bytes()

    e_shoff = struct.unpack_from("<I", elf, 32)[0]
    e_shentsize, e_shnum, e_shstrndx = struct.unpack_from("<HHH", elf, 46)
    shdrs = [struct.unpack_from("<10I", elf, e_shoff + i * e_shentsize) for i in range(e_shnum)]
    shstr_off = shdrs[e_shstrndx][4]

    text_bytes = symtab = strtab_off = None
    for sh in shdrs:
        name = _read_cstr(elf, shstr_off + sh[0])
        if name == ".text":
            assert sh[3] == base_addr
            text_bytes = elf[sh[4] : sh[4] + sh[5]]
        elif sh[1] == 2:
            symtab = sh
        elif name == ".strtab":
            strtab_off = sh[4]
    assert text_bytes is not None and symtab is not None and strtab_off is not None
    sym_map = {}
    for off in range(0, symtab[5], symtab[9]):
        st_name, st_value = struct.unpack_from("<II", elf, symtab[4] + off)
        if st_name:
            sym_map[_read_cstr(elf, strtab_off + st_name)] = st_value
    return text_bytes, sym_map


def build_hdmi32_fx30_v1(img: bytes):
    """Build 4B-aligned sites and guards for hdmi32_fx30_v1 (zero overlap with lcd32dsq_fx30_v1)."""
    rd = lambda a, n: img[a - CP_BASE : a - CP_BASE + n]

    # 1. picture_ratio (0x1e3024): 0x1e3088..0x1e30a0 (24 bytes = 6 aligned words; keep 0x1e309e `8ab2`).
    #    Disjoint from lcd32dsq_fx30_v1 (which patches 0x1e3048..0x1e304c).
    stock_pict = rd(0x1E3088, 24)
    assert_disasm_full(
        stock_pict[:-2],
        0x1E3088,
        [
            "movs r0, #0",
            "strh.w r1, [ip, #4]",
            "b #0x1e30ec",
            "movs r0, #0",
            "strh.w r0, [ip]",
            "strh.w r0, [ip, #2]",
            "lsrs r0, r1, #0x10",
            "b #0x1e30da",
        ],
    )
    assert stock_pict[-2:] == bytes.fromhex("8ab2")
    assert_disasm_full(rd(0x1E302C, 4), 0x1E302C, ["cmp r3, #5", "bhi #0x1e3090"])
    assert_disasm_full(rd(0x1E3066, 4), 0x1E3066, ["cmp r3, #2", "bne #0x1e3090"])
    assert_disasm_full(
        rd(0x1E30D0, 14),
        0x1E30D0,
        ["movs r2, #0", "strh.w r2, [ip]", "strh.w r2, [ip, #2]", "strh.w r1, [ip, #4]"],
    )

    new_pict = (
        bytes.fromhex("080c")
        + encode_thumb_b(0x1E308A, 0x1E30D0)
        + bytes.fromhex("0320")
        + encode_thumb_b(0x1E308E, 0x1E306A)
        + bytes.fromhex("022a")
        + encode_thumb_bcc(0x1E3092, 1, 0x1E3088)
        + bytes.fromhex("4ff0020e")
        + bytes.fromhex("002b")
        + encode_thumb_bcc(0x1E309A, 0, 0x1E308C)
        + encode_thumb_b(0x1E309C, 0x1E3088)
        + stock_pict[-2:]
    )
    assert len(new_pict) == 24
    assert_disasm_full(
        new_pict[:-2],
        0x1E3088,
        [
            "lsrs r0, r1, #0x10",
            "b #0x1e30d0",
            "movs r0, #3",
            "b #0x1e306a",
            "cmp r2, #2",
            "bne #0x1e3088",
            "mov.w lr, #2",
            "cmp r3, #0",
            "beq #0x1e308c",
            "b #0x1e3088",
        ],
    )
    check_no_straddling_32bit(new_pict[:-2], 0x1E3088)
    # Two-phase 0x1e3090 write so no intermediate state in 0x1e3088..0x1e309f exposes a torn instruction:
    # phase 1 installs `lsrs r0, r1, #16; b #0x1e30d0` (stock-equivalent full-rect path), then 0x1e3088..0x1e3094
    # are written while dead, and phase 2 installs the final word at 0x1e3090 last.
    phase1_0x1e3090 = bytes.fromhex("080c") + encode_thumb_b(0x1E3092, 0x1E30D0)
    assert phase1_0x1e3090 == bytes.fromhex("080c1de0")
    assert_disasm_full(phase1_0x1e3090, 0x1E3090, ["lsrs r0, r1, #0x10", "b #0x1e30d0"])
    pict_tail_order = [0x1E3088, 0x1E308C, 0x1E309C, 0x1E3098, 0x1E3094]

    # 2. hdmi_desqueeze_ratio (0x1e33a8):
    #    1.5x (code 2): 0x1e33f8..0x1e3404 (3 aligned words; keep 0x1e3402 `tbb [pc, r0]` first halfword `dfe8`) + 0x1e345c
    stock_hd15 = rd(0x1E33F8, 12)
    assert_disasm_full(stock_hd15[:-2], 0x1E33F8, ["blx r1", "cmp r0, #7", "bhi #0x1e344c", "movs r5, #3", "movs r4, #8"])
    assert_disasm_full(rd(0x1E3402, 4), 0x1E3402, ["tbb [pc, r0]"])
    new_hd15 = (
        stock_hd15[:2]
        + bytes.fromhex("042509240728")
        + encode_thumb_bcc(0x1E3400, 8, 0x1E344C)
        + stock_hd15[10:]
    )
    assert_disasm_full(new_hd15[:-2], 0x1E33F8, ["blx r1", "movs r5, #4", "movs r4, #9", "cmp r0, #7", "bhi #0x1e344c"])
    check_no_straddling_32bit(new_hd15[:-2], 0x1E33F8)
    # Two-phase 0x1e33fc write so `tbb [pc, r0]` is never unguarded and `r5` is never uninitialized:
    # phase 1 installs `b #0x1e344c; cmp r0, #7` at 0x1e33fc (routing all aspects safely to alt-aspect fallback),
    # then 0x1e3400 (`bhi #0x1e344c; tbb_hi`) and 0x1e33f8 (`blx r1; movs r5, #4`) are written while 0x1e3400..0x1e3404
    # is isolated, and phase 2 activates `movs r4, #9; cmp r0, #7` at 0x1e33fc last.
    phase1_0x1e33fc = encode_thumb_b(0x1E33FC, 0x1E344C) + bytes.fromhex("0728")
    assert phase1_0x1e33fc == bytes.fromhex("26e00728")
    assert_disasm_full(phase1_0x1e33fc, 0x1E33FC, ["b #0x1e344c", "cmp r0, #7"])

    stock_hd15b = rd(0x1E345C, 4)
    assert_disasm_full(stock_hd15b, 0x1E345C, ["beq #0x1e3468", "cmp r0, #5"])
    new_hd15b = encode_thumb_bcc(0x1E345C, 0, 0x1E348A) + stock_hd15b[2:]
    assert_disasm_full(new_hd15b, 0x1E345C, ["beq #0x1e348a", "cmp r0, #5"])

    #    2.0x (code 4): 0x1e3468..0x1e346c (3/8 -> 1/3)
    stock_hd20 = rd(0x1E3468, 4)
    assert_disasm_full(stock_hd20, 0x1E3468, ["movs r5, #3", "movs r4, #8"])
    new_hd20 = bytes.fromhex("01250324")
    assert_disasm_full(new_hd20, 0x1E3468, ["movs r5, #1", "movs r4, #3"])

    #    1.3x (code 1) & 1.65x (code 3) at 0x1e34f0..0x1e34fc (45/104 -> 20/39, 15/44 -> 40/99)
    stock_hd13_165 = rd(0x1E34F0, 12)
    assert_disasm_full(
        stock_hd13_165,
        0x1E34F0,
        ["movs r5, #0x2d", "movs r4, #0x68", "b #0x1e348a", "movs r5, #0xf", "movs r4, #0x2c", "b #0x1e348a"],
    )
    new_hd13_165 = (
        bytes.fromhex("14252724")
        + stock_hd13_165[4:6]
        + bytes.fromhex("28256324")
        + stock_hd13_165[10:12]
    )
    assert_disasm_full(
        new_hd13_165,
        0x1E34F0,
        ["movs r5, #0x14", "movs r4, #0x27", "b #0x1e348a", "movs r5, #0x28", "movs r4, #0x63", "b #0x1e348a"],
    )

    # 3. Disable 2.0x 4:3 centre crop cleanly at 4B-aligned 0x663af0 (disjoint from lcd32dsq_fx30_v1 sites 0x663b0c/0x663b3c and guards 0x663adc..0x663aec, 0x663afc..0x663b0c)
    stock_crop = rd(0x663AF0, 4)
    assert_disasm_full(rd(0x663AEA, 6), 0x663AEA, ["bl #0x677744", "cmp r0, #1"])
    assert_disasm_full(stock_crop[:2], 0x663AF0, ["bne #0x663bc6"])
    assert_disasm_full(rd(0x663AF2, 4), 0x663AF2, ["bl #0x679f18"])
    new_crop = encode_thumb_b(0x663AF0, 0x663BC6) + stock_crop[2:]
    assert_disasm_full(new_crop[:2], 0x663AF0, ["b #0x663bc6"])

    sites = [
        {
            "ram_address": "0x1e3090",
            "old": stock_pict[8:12].hex(),
            "new": phase1_0x1e3090.hex(),
            "note": "picture_ratio 3:2 HDMI pillarbox phase-1 @ 0x1e3090 (lsrs r0, r1, #16; b 0x1e30d0)",
        }
    ]
    for a in pict_tail_order:
        off = a - 0x1E3088
        sites.append({
            "ram_address": hex(a),
            "old": stock_pict[off : off + 4].hex(),
            "new": new_pict[off : off + 4].hex(),
            "note": f"picture_ratio 3:2 HDMI pillarbox word @ {a:#x} (4B aligned, phase-1 active)",
        })
    sites.append({
        "ram_address": "0x1e3090",
        "old": phase1_0x1e3090.hex(),
        "new": new_pict[8:12].hex(),
        "note": "picture_ratio 3:2 HDMI pillarbox phase-2 final word @ 0x1e3090",
    })
    # Two-phase 1.5x (code 2) @ 0x1e33f8..0x1e3404
    sites.append({
        "ram_address": "0x1e33fc",
        "old": stock_hd15[4:8].hex(),
        "new": phase1_0x1e33fc.hex(),
        "note": "hdmi_desqueeze_ratio 1.5x (code 2) phase-1 @ 0x1e33fc (b 0x1e344c; cmp r0, #7)",
    })
    sites.append({
        "ram_address": "0x1e3400",
        "old": stock_hd15[8:12].hex(),
        "new": new_hd15[8:12].hex(),
        "note": "hdmi_desqueeze_ratio 1.5x (code 2): bhi before TBB @ 0x1e3400 (phase-1 isolated)",
    })
    sites.append({
        "ram_address": "0x1e33f8",
        "old": stock_hd15[0:4].hex(),
        "new": new_hd15[0:4].hex(),
        "note": "hdmi_desqueeze_ratio 1.5x (code 2): movs r5, #4 @ 0x1e33f8 (phase-1 isolated)",
    })
    sites.append({
        "ram_address": "0x1e33fc",
        "old": phase1_0x1e33fc.hex(),
        "new": new_hd15[4:8].hex(),
        "note": "hdmi_desqueeze_ratio 1.5x (code 2) phase-2 final word @ 0x1e33fc (movs r4, #9; cmp r0, #7)",
    })
    for a, old_b, new_b, label in (
        (0x1E345C, stock_hd15b, new_hd15b, "hdmi_desqueeze_ratio 1.5x 16:9 keep 4/9 (skip 2.0x branch)"),
        (0x1E3468, stock_hd20, new_hd20, "hdmi_desqueeze_ratio 2.0x (code 4) 3/8 -> 1/3 (3:1 whole frame)"),
        (0x1E34F0, stock_hd13_165[0:4], new_hd13_165[0:4], "hdmi_desqueeze_ratio 1.3x 20/39 (16:9)"),
        (0x1E34F8, stock_hd13_165[8:12], new_hd13_165[8:12], "hdmi_desqueeze_ratio 1.65x den 44 -> 99 (shrink before num->40)"),
        (0x1E34F4, stock_hd13_165[4:8], new_hd13_165[4:8], "hdmi_desqueeze_ratio 1.65x num 15 -> 40"),
        (0x663AF0, stock_crop, new_crop, "desqueeze 2.0x 4:3 centre crop disabled (0x663af0 bne->b, disjoint from S16)"),
    ):
        sites.append({
            "ram_address": hex(a),
            "old": old_b.hex(),
            "new": new_b.hex(),
            "note": f"{label} @ {a:#x}",
        })

    guard_specs = [
        (0x1E3078, 16, "picture_ratio rounding before 0x1e3088"),
        (0x1E30A0, 16, "picture_ratio letterbox branch after 0x1e309c"),
        (0x1E33E8, 16, "hdmi_desqueeze_ratio 1.3x TBB before 0x1e33f8"),
        (0x1E344C, 16, "hdmi_desqueeze_ratio 1.5x 17:9 path before 0x1e345c"),
        (0x1E346C, 16, "hdmi_desqueeze_ratio 1.65x handler after 0x1e3468"),
        (0x1E34DC, 16, "hdmi_desqueeze_ratio centering epilogue before 0x1e34f0"),
        (0x1E34FC, 16, "function after hdmi_desqueeze_ratio epilogue"),
        (0x663AEC, 4, "desqueeze 2.0x crop is_desqueeze cmp immediately before 0x663af0"),
        (0x663AF4, 8, "desqueeze 2.0x crop branch targets immediately after 0x663af0"),
    ]
    guards = [{"ram_address": hex(a), "bytes": rd(a, n).hex(), "note": note} for a, n, note in guard_specs]

    return {
        "schema_version": 1,
        "design": "hdmi32_fx30_v1",
        "build": "fx30_601",
        "kind": "ram_words",
        "camera": "ILME-FX30 (FX30), firmware 6.01",
        "title": "Clean 3:2 pillarboxed HDMI (1620x1080 / 3240x2160) & uncropped 3:2 anamorphic HDMI de-squeeze (volatile cpapp RAM)",
        "status": "OFFLINE-EMULATED ONLY — NOT YET RUN ON PHYSICAL HARDWARE",
        "target_binary": "cpapp-b.bin",
        "artifact_sha256": CP_SHA256,
        "generated_by": "windows/tools/modding/fx30/gen_fx30_hdmi32.py",
        "persistent_writes": False,
        "ordered": True,
        "compatible_with": [
            "ogsq_fx30_v2",
            "ogsq_fx30_v2b",
            "outsz2560_fx30_v1",
            "ogfile2560_hs_s_fx30_v1",
            "ogfile2560_hs_s_fx30_v2",
            "og57n_fx30_v1",
            "og57cp_fx30_v1",
            "ogfile57r300m1_fx30_v3",
            "ogfile57r300m1_fx30_v4",
            "lcd32dsq_fx30_v1",
            "ddxbase_fx30_v1",
            "hdmi32_pro_fx30_v1",
        ],
        "summary": {
            "sites": len(sites),
            "unique_sites": len({s["ram_address"] for s in sites}),
            "bytes": len({s["ram_address"] for s in sites}) * 4,
            "guards": len(guards),
            "all_words_4byte_aligned": True,
            "zero_torn_thumb2_halfwords": True,
        },
        "sites": sites,
        "guards": guards,
    }


def build_hdmi32_pro_fx30_v1(img: bytes, zig_cc):
    rd = lambda a, n: img[a - CP_BASE : a - CP_BASE + n]
    cave_addr = PRO_CAVE_WINDOW[0]
    drv_lo = DRV_GLOBAL & 0xFFFF
    drv_hi = (DRV_GLOBAL >> 16) & 0xFFFF

    syms_in = {
        "fn_is_dsq": 0x677744 + 1,
        "ret_vdf_dsq": 0x1E323A + 1,
        "ret_vdf_stock": 0x1E3230 + 1,
        "ret_vdf_end": 0x1E3256 + 1,
    }
    asm = f"""
.syntax unified
.thumb
.fpu vfpv3-d16
.text

/* pillarbox_rect_3x2(u16 *rect = r0): enforce 3:2 aspect inside rect {{x, y, w, h}} without upscaling */
.global pillarbox_rect_3x2
.thumb_func
pillarbox_rect_3x2:
    ldrh r1, [r0, #4]
    ldrh r2, [r0, #6]
    cbz r1, 9f
    cbz r2, 9f
    lsls r3, r1, #1
    add.w ip, r2, r2, lsl #1
    cmp r3, ip
    beq 9f
    bhi 1f
    movw ip, #0xaaab
    movt ip, #0xaaaa
    umull ip, r3, r3, ip
    lsrs r3, r3, #1
    bic r3, r3, #1
    subs.w ip, r2, r3
    ldrh r2, [r0, #2]
    add.w r2, r2, ip, lsr #1
    bic r2, r2, #1
    strh r2, [r0, #2]
    strh r3, [r0, #6]
9:
    bx lr
1:
    lsrs.w r3, ip, #1
    bic r3, r3, #3
    subs.w ip, r1, r3
    ldrh r1, [r0]
    add.w r1, r1, ip, lsr #1
    bic r1, r1, #1
    strh r1, [r0]
    strh r3, [r0, #4]
    bx lr

/* should_apply_3x2() -> r0 in {{0, 1}}: checks *(u8*)0x1e3090 == 0x02 (hdmi32_fx30_v1), else open-gate drive mode */
.global should_apply_3x2
.thumb_func
should_apply_3x2:
    push {{lr}}
    movw r0, #0x3090
    movt r0, #0x001e
    ldrb r0, [r0]
    cmp r0, #2
    beq 2f
    bl is_open_gate_drive_mode
    pop {{pc}}
2:
    movs r0, #1
    pop {{pc}}

/* Hook 1 @ 0x1e3224 (cmp.w sl, #4): HDMI VDF OSD rect preservation at orig_sp + 0x38 */
.global h1_vdf_osd
.thumb_func
h1_vdf_osd:
    push {{r0, r1, r2, r3, lr}}
    cmp.w sl, #4
    bne 2f
    ldrh.w r0, [sp, #0x44]
    cbnz r0, 2f
    bl should_apply_3x2
    cbz r0, 3f
    mov r0, sb
    bl fn_is_dsq
    cmp r0, #1
    beq 1f
    add r0, sp, #0x4c
    bl pillarbox_rect_3x2
2:
    pop.w {{r0, r1, r2, r3, lr}}
    b.w ret_vdf_end
1:
    pop.w {{r0, r1, r2, r3, lr}}
    b.w ret_vdf_dsq
3:
    pop.w {{r0, r1, r2, r3, lr}}
    b.w ret_vdf_stock

/* Hook 2a @ 0x661f3c (blx r1; mov r6, r0): save panel_aspect (r8) into unused stack slot [sp, #0x38] */
.global h2_save_aspect
.thumb_func
h2_save_aspect:
    str.w r8, [sp, #0x38]
    push {{lr}}
    blx r1
    mov r6, r0
    pop {{pc}}

/* Hook 2b @ 0x662074 (add r1, sp, #0x30; mov r0, r4): chunk 0x17 HDMI OSD rect preservation when panel_aspect == 2 */
.global h2_chunk17_osd
.thumb_func
h2_chunk17_osd:
    push {{r2, r3, lr}}
    ldr r1, [sp, #0x44]
    cmp r1, #2
    bne 1f
    bl should_apply_3x2
    cbz r0, 1f
    mov r0, r4
    bl fn_is_dsq
    cmp r0, #1
    beq 1f
    add r0, sp, #0x3c
    bl pillarbox_rect_3x2
1:
    pop {{r2, r3, lr}}
    add r1, sp, #0x30
    mov r0, r4
    bx lr

/* is_open_gate_drive_mode(): *(u16*)DRV_GLOBAL & 0x1fff in {{0x820, 0x880, 0x890, 0x8c0, 0x8d0}} */
.global is_open_gate_drive_mode
.thumb_func
is_open_gate_drive_mode:
    movw r0, #{drv_lo:#x}
    movt r0, #{drv_hi:#x}
    ldrh r0, [r0]
    ubfx r0, r0, #0, #13
    cmp.w r0, #0x820
    beq 1f
    bic r0, r0, #0x10
    cmp.w r0, #0x880
    it ne
    cmpne.w r0, #0x8c0
    beq 1f
    movs r0, #0
    bx lr
1:
    movs r0, #1
    bx lr
.balign 4
"""
    cave, syms = assemble_thumb2(zig_cc, asm, cave_addr, syms_in)
    assert len(cave) % 4 == 0
    assert cave_addr + len(cave) <= PRO_CAVE_WINDOW[1], f"cave overflow: {cave_addr + len(cave):#x} > {PRO_CAVE_WINDOW[1]:#x}"
    assert rd(PRO_PRE_GUARD, 16 + len(cave) + 16) == b"\x00" * (16 + len(cave) + 16), "cave region not dead zeros"
    assert_disasm_full(cave, cave_addr)

    old_h1 = rd(0x1E3224, 4)
    assert_disasm_full(old_h1, 0x1E3224, ["cmp.w sl, #4"])
    new_h1 = encode_thumb2_b_w(0x1E3224, syms["h1_vdf_osd"] & ~1)
    assert_disasm_full(new_h1, 0x1E3224, [f"b.w #{syms['h1_vdf_osd'] & ~1:#x}"])

    old_h2a = rd(0x661F3C, 4)
    assert_disasm_full(old_h2a, 0x661F3C, ["blx r1", "mov r6, r0"])
    new_h2a = encode_thumb2_bl(0x661F3C, syms["h2_save_aspect"] & ~1)
    assert_disasm_full(new_h2a, 0x661F3C, [f"bl #{syms['h2_save_aspect'] & ~1:#x}"])

    old_h2b = rd(0x662074, 4)
    assert_disasm_full(old_h2b, 0x662074, ["add r1, sp, #0x30", "mov r0, r4"])
    new_h2b = encode_thumb2_bl(0x662074, syms["h2_chunk17_osd"] & ~1)
    assert_disasm_full(new_h2b, 0x662074, [f"bl #{syms['h2_chunk17_osd'] & ~1:#x}"])

    assert_disasm_full(rd(0x677744, 12), 0x677744, ["push {r4, r6, r7, lr}", "add r7, sp, #8", "mov r4, r0", "ldr r0, [r4]", "ldr.w r1, [r0, #0x758]"])
    assert_disasm_full(rd(0x1E3230, 6), 0x1E3230, ["mov r0, sb", "bl #0x677744"])
    assert_disasm_full(rd(0x1E3256, 6), 0x1E3256, ["ldr.w r0, [sb]", "movs r1, #1"])

    sites = [
        {
            "ram_address": hex(cave_addr + off),
            "old": "00000000",
            "new": cave[off : off + 4].hex(),
            "note": f"hdmi32_pro_fx30_v1 cave word +{off:#x}",
        }
        for off in range(0, len(cave), 4)
    ]
    sites.append({"ram_address": "0x661f3c", "old": old_h2a.hex(), "new": new_h2a.hex(), "note": "Hook 2a chunk 0x17: save panel_aspect into [sp, #0x38]"})
    sites.append({"ram_address": "0x662074", "old": old_h2b.hex(), "new": new_h2b.hex(), "note": "Hook 2b chunk 0x17: preserve 3:2 HDMI OSD rect when panel_aspect==2 & !dsq"})
    sites.append({"ram_address": "0x1e3224", "old": old_h1.hex(), "new": new_h1.hex(), "note": "Hook 1 VDF HDMI OSD: preserve 3:2 rect when !dsq, else allow de-squeeze"})

    guard_specs = [
        (PRO_PRE_GUARD, "zero guard immediately before pro cave"),
        (cave_addr + len(cave), "zero guard immediately after pro cave"),
        (0x1E3214, "VDF HDMI OSD call before 0x1e3224 hook"),
        (0x1E3228, "VDF HDMI OSD branch + stack check after 0x1e3224 hook"),
        (0x661F2C, "chunk 0x17 panel_aspect call before 0x661f3c hook"),
        (0x661F40, "chunk 0x17 fit_mode call after 0x661f3c hook"),
        (0x662064, "chunk 0x17 osd even-align before 0x662074 hook"),
        (0x662078, "chunk 0x17 osd vtable call after 0x662074 hook"),
        (0x677744, "is_desqueeze_enabled entry called by pro cave"),
    ]
    guards = [{"ram_address": hex(a), "bytes": rd(a, 16).hex(), "note": note} for a, note in guard_specs]

    return {
        "schema_version": 1,
        "design": "hdmi32_pro_fx30_v1",
        "build": "fx30_601",
        "kind": "ram_words",
        "camera": "ILME-FX30 (FX30), firmware 6.01",
        "title": "HDMI Cinema OSD / VDF & chunk 0x17 3:2 OSD rect preservation (volatile cpapp RAM)",
        "status": "OFFLINE-EMULATED ONLY — NOT YET RUN ON PHYSICAL HARDWARE",
        "target_binary": "cpapp-b.bin",
        "artifact_sha256": CP_SHA256,
        "generated_by": "windows/tools/modding/fx30/gen_fx30_hdmi32.py",
        "persistent_writes": False,
        "ordered": True,
        "compatible_with": [
            "ogsq_fx30_v2",
            "ogsq_fx30_v2b",
            "outsz2560_fx30_v1",
            "ogfile2560_hs_s_fx30_v1",
            "ogfile2560_hs_s_fx30_v2",
            "og57n_fx30_v1",
            "og57cp_fx30_v1",
            "ogfile57r300m1_fx30_v3",
            "ogfile57r300m1_fx30_v4",
            "lcd32dsq_fx30_v1",
            "ddxbase_fx30_v1",
            "hdmi32_fx30_v1",
        ],
        "summary": {
            "sites": len(sites),
            "bytes": len(sites) * 4,
            "guards": len(guards),
            "cave_range": [hex(cave_addr), hex(cave_addr + len(cave))],
            "cave_bytes": len(cave),
            "hook_1_vdf": "0x1e3224",
            "hook_2a_chunk17_save": "0x661f3c",
            "hook_2b_chunk17": "0x662074",
        },
        "sites": sites,
        "guards": guards,
    }


def write_expected_header(design: dict, out_path: Path):
    name = design["design"]
    sites = design["sites"]
    guards = design["guards"]
    lines = [
        f"/* Auto-generated by {design['generated_by']} for {name}. DO NOT EDIT. */",
        f"/* Status: {design['status']} */",
        "",
        f'#define WORDS_DESIGN "{name}"',
        "#define WORDS_ORDERED 1",
        "",
        "struct ram_word { u32 address; u8 stock[4]; u8 changed[4]; };",
        "struct ram_guard { u32 address; u32 len; u8 bytes[16]; };",
        "",
        "static const struct ram_word ram_words[] = {",
    ]
    first_val = {}
    last_val = {}
    for s in sites:
        a = int(s["ram_address"], 16)
        old_b = bytes.fromhex(s["old"])
        new_b = bytes.fromhex(s["new"])
        assert a % 4 == 0 and len(old_b) == 4 and len(new_b) == 4 and old_b != new_b
        if a in last_val:
            assert old_b == last_val[a], f"Unchained write at {a:#x}: old {old_b.hex()} != prev new {last_val[a].hex()}"
        else:
            first_val[a] = old_b
        last_val[a] = new_b
        lines.append(f"    {{ 0x{a:08x}U, {{ {hx(old_b)} }}, {{ {hx(new_b)} }} }}, /* {s['note']} */")
    for a in first_val:
        assert first_val[a] != last_val[a], f"Chained writes cancel out at {a:#x}"
    lines += ["};", "", "static const struct ram_guard ram_guards[] = {"]
    for g in guards:
        a = int(g["ram_address"], 16)
        gb = bytes.fromhex(g["bytes"])
        assert len(gb) <= 16
        pad = gb + b"\x00" * (16 - len(gb))
        lines.append(f"    {{ 0x{a:08x}U, {len(gb)}U, {{ {hx(pad)} }} }}, /* {g['note']} */")
    lines += ["};", ""]
    out_path.write_text("\n".join(lines), encoding="utf8")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--cpapp", type=Path, default=default_cpapp())
    a = ap.parse_args()

    img = a.cpapp.read_bytes()
    assert hashlib.sha256(img).hexdigest() == CP_SHA256, f"cpapp-b.bin sha256 mismatch: {a.cpapp}"
    zig_cc = find_zig_cc()

    DESIGNS_DIR.mkdir(parents=True, exist_ok=True)
    for design in (build_hdmi32_fx30_v1(img), build_hdmi32_pro_fx30_v1(img, zig_cc)):
        seen_stock = {}
        for s in design["sites"]:
            a = int(s["ram_address"], 16)
            if a not in seen_stock:
                seen_stock[a] = bytes.fromhex(s["old"])
                assert img[a - CP_BASE : a - CP_BASE + 4] == seen_stock[a], f"Stock mismatch at {a:#x}"
        out_json = DESIGNS_DIR / f"{design['design']}.json"
        out_h = HELPER_DIR / f"expected_words_{design['design']}.h"
        out_json.write_text(json.dumps(design, indent=1) + "\n", encoding="utf8")
        write_expected_header(design, out_h)
        print(f"Wrote {out_json} ({design['summary']['sites']} sites, {design['summary']['guards']} guards) and {out_h}")


if __name__ == "__main__":
    main()
