"""Run the three cardspeed400 helper libraries (W36 check, W37 apply, W38 put back; design cardspeed400_fx30_v1)
in Unicorn against a simulated FX30 6.01 process, and (when LIBMPR.so is supplied) execute
RateCheck::GetMediaTransferRateInh directly on the memory state produced by W37 (apply) and W38 (put back).

Offline emulation only; nothing is sent anywhere.
  python -B emu_cs400_fx30.py DESIGN_JSON LIB36 LIB37 LIB38 [LIBMPR_SO]
"""
import json
import struct
import sys
from pathlib import Path

from elftools.elf.elffile import ELFFile
from unicorn import Uc, UC_ARCH_ARM64, UC_HOOK_CODE, UC_HOOK_INTR, UC_MODE_ARM
from unicorn.arm64_const import (
    UC_ARM64_REG_CPACR_EL1,
    UC_ARM64_REG_SP,
    UC_ARM64_REG_X0,
    UC_ARM64_REG_X1,
    UC_ARM64_REG_X2,
    UC_ARM64_REG_X3,
    UC_ARM64_REG_X8,
    UC_ARM64_REG_X30,
)

sys.dont_write_bytecode = True

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

PAGE = 4096
O_RDWR = 2
LOAD_BASE = 0x7F60000000
DATA_DELTA = 0x10000

DEFAULT_MAPS = "\n".join([
    f"{LOAD_BASE:x}-{LOAD_BASE + 0x2e2000:x} r-xp 00000000 fd:00 42 /usr/lib/libmpr.so",
    f"{LOAD_BASE + 0x2f2000:x}-{LOAD_BASE + 0x360000:x} rw-p 002e2000 fd:00 42 /usr/lib/libmpr.so",
]) + "\n"


def sparse_libmpr_from_design(design):
    """Build a minimal sparse libmpr.so byte image from design JSON when the firmware file is absent."""
    img = bytearray(0x360000)
    elf = bytes.fromhex(design["elf_header"]["stock"])
    img[0:len(elf)] = elf
    g_fo = int(design["guard"]["file_off"], 16)
    g_bytes = bytes.fromhex(design["guard"]["stock"])
    img[g_fo:g_fo + len(g_bytes)] = g_bytes
    for dg in design["data_guards"]:
        fo = int(dg["file_off"], 16)
        b = bytes.fromhex(dg["stock"])
        img[fo:fo + len(b)] = b
    return bytes(img)


class MprProcess:
    """Simulated FX30 6.01 process with multi-segment /usr/lib/libmpr.so mappings."""

    def __init__(self, libmpr, maps_text=DEFAULT_MAPS):
        self.z = libmpr
        self.maps_text = maps_text
        self.regions = []
        for line in maps_text.splitlines():
            if not line.strip():
                continue
            p = line.split(None, 5)
            lo, hi = (int(x, 16) for x in p[0].split("-"))
            self.regions.append([lo, hi, p[1], int(p[2], 16), p[5].strip() if len(p) > 5 else ""])
        base = [r for r in self.regions if r[4].endswith("/libmpr.so") and r[3] == 0]
        assert len(base) == 1
        self.base = base[0][0]
        self.pages, self.written = {}, set()

    def clone(self):
        c = object.__new__(MprProcess)
        c.__dict__.update(self.__dict__)
        c.pages = {pa: bytearray(d) for pa, d in self.pages.items()}
        c.written = set()
        return c

    def region_of(self, addr):
        for r in self.regions:
            if r[0] <= addr < r[1] and r[2] != "---p":
                return r
        return None

    def page(self, pa):
        if pa not in self.pages:
            r = self.region_of(pa)
            data = bytearray(PAGE)
            if r and r[4].endswith("/libmpr.so"):
                fo = r[3] + (pa - r[0])
                chunk = self.z[fo:fo + PAGE]
                data[:len(chunk)] = chunk
            self.pages[pa] = data
        return self.pages[pa]

    def read(self, addr, n):
        out = bytearray()
        while n:
            if not self.region_of(addr):
                return None
            pa = addr & ~(PAGE - 1)
            off = addr - pa
            take = min(n, PAGE - off)
            out.extend(self.page(pa)[off:off + take])
            addr += take
            n -= take
        return bytes(out)

    def write(self, addr, data):
        i = 0
        n = len(data)
        while i < n:
            if not self.region_of(addr + i):
                return i
            pa = (addr + i) & ~(PAGE - 1)
            off = (addr + i) - pa
            take = min(n - i, PAGE - off)
            pg = self.page(pa)
            pg[off:off + take] = data[i:i + take]
            self.written.add(pa)
            i += take
        return n


class RunResult:
    def __init__(self):
        self.text = ""
        self.fault = None
        self.bad = None
        self.writes = []
        self.opened_mem_flags = None


def outcome(text):
    for ln in text.splitlines():
        if "== level 36 verdict: " in ln:
            v = ln.split("verdict: ", 1)[1].split(":", 1)[0].strip().lower()
            return v
        if ln.startswith("DONE: "):
            return "done"
        if ln.startswith("NOTHING TO DO"):
            return "nothing to do"
        if ln.startswith("NOT DONE: ") or ln.startswith("UNDO INCOMPLETE"):
            return "rolled back"
    return "unknown"


def run_elf(so_path, proc, maps_override=None, fail_mem_open=False, result_exists=False,
            fail_write=None, unseen_write=None, short_write=None):
    res = RunResult()
    mu = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
    mu.reg_write(UC_ARM64_REG_CPACR_EL1, mu.reg_read(UC_ARM64_REG_CPACR_EL1) | (3 << 20))
    ELF_BASE = 0x10000000
    STACK = 0x20000000
    STOP = 0x30000000
    mu.mem_map(ELF_BASE, 0x100000)
    mu.mem_map(STACK, 0x100000)
    mu.mem_map(STOP, 0x1000)

    raw_elf = Path(so_path).read_bytes()
    elf = ELFFile(Path(so_path).open("rb"))
    for seg in elf.iter_segments():
        if seg["p_type"] == "PT_LOAD":
            mu.mem_write(ELF_BASE + seg["p_vaddr"], seg.data())
    for sec in elf.iter_sections():
        if sec["sh_type"] == "SHT_RELA":
            for rel in sec.iter_relocations():
                if rel["r_info_type"] == 1027:
                    mu.mem_write(ELF_BASE + rel["r_offset"], struct.pack("<Q", ELF_BASE + rel["r_addend"]))
    sec_ia = elf.get_section_by_name(".init_array")
    init_fns = []
    if sec_ia is not None:
        raw_ia = bytes(mu.mem_read(ELF_BASE + sec_ia["sh_addr"], sec_ia["sh_size"]))
        for o in range(0, len(raw_ia), 8):
            fn = struct.unpack_from("<Q", raw_ia, o)[0]
            if fn:
                init_fns.append(fn)

    maps_bytes = (maps_override if maps_override is not None else proc.maps_text).encode("ascii")
    out_buf = bytearray()
    fds = {}
    next_fd = [10]
    write_idx = [0]
    unseen = {}

    def read_cstr(addr):
        out = bytearray()
        while len(out) < 512:
            b = bytes(mu.mem_read(addr + len(out), 1))[0]
            if b == 0:
                break
            out.append(b)
        return out.decode("ascii", "replace")

    def on_intr(uc, _intno, _ud):
        nr = uc.reg_read(UC_ARM64_REG_X8)
        a0 = uc.reg_read(UC_ARM64_REG_X0)
        a1 = uc.reg_read(UC_ARM64_REG_X1)
        a2 = uc.reg_read(UC_ARM64_REG_X2)
        a3 = uc.reg_read(UC_ARM64_REG_X3)

        if nr == 56:  # openat
            path = read_cstr(a1)
            if path.endswith("readcheck_result.txt"):
                if result_exists:
                    uc.reg_write(UC_ARM64_REG_X0, (-17) & 0xFFFFFFFFFFFFFFFF)
                else:
                    fd = next_fd[0]; next_fd[0] += 1
                    fds[fd] = ["out", 0]
                    uc.reg_write(UC_ARM64_REG_X0, fd)
            elif path == "/proc/self/maps":
                fd = next_fd[0]; next_fd[0] += 1
                fds[fd] = ["maps", 0]
                uc.reg_write(UC_ARM64_REG_X0, fd)
            elif path == "/proc/self/mem":
                if fail_mem_open:
                    uc.reg_write(UC_ARM64_REG_X0, (-13) & 0xFFFFFFFFFFFFFFFF)
                else:
                    res.opened_mem_flags = a2
                    fd = next_fd[0]; next_fd[0] += 1
                    fds[fd] = ["mem", 0]
                    uc.reg_write(UC_ARM64_REG_X0, fd)
            else:
                uc.reg_write(UC_ARM64_REG_X0, (-2) & 0xFFFFFFFFFFFFFFFF)
        elif nr == 63:  # read
            st = fds.get(a0)
            if st and st[0] == "maps":
                chunk = maps_bytes[st[1]:st[1] + a2]
                if chunk:
                    uc.mem_write(a1, chunk)
                st[1] += len(chunk)
                uc.reg_write(UC_ARM64_REG_X0, len(chunk))
            else:
                uc.reg_write(UC_ARM64_REG_X0, 0)
        elif nr == 64:  # write
            st = fds.get(a0)
            if st and st[0] == "out":
                out_buf.extend(bytes(uc.mem_read(a1, a2)))
            uc.reg_write(UC_ARM64_REG_X0, a2)
        elif nr == 57:  # close
            fds.pop(a0, None)
            uc.reg_write(UC_ARM64_REG_X0, 0)
        elif nr == 67:  # pread64
            st = fds.get(a0)
            if not st or st[0] != "mem":
                uc.reg_write(UC_ARM64_REG_X0, (-9) & 0xFFFFFFFFFFFFFFFF)
                return
            data = proc.read(a3, a2)
            if data is None:
                uc.reg_write(UC_ARM64_REG_X0, (-5) & 0xFFFFFFFFFFFFFFFF)
            else:
                buf = bytearray(data)
                for k in range(a2):
                    if (a3 + k) in unseen:
                        buf[k] = unseen[a3 + k]
                uc.mem_write(a1, bytes(buf))
                uc.reg_write(UC_ARM64_REG_X0, len(buf))
        elif nr == 68:  # pwrite64
            st = fds.get(a0)
            if not st or st[0] != "mem" or res.opened_mem_flags != O_RDWR:
                uc.reg_write(UC_ARM64_REG_X0, (-9) & 0xFFFFFFFFFFFFFFFF)
                return
            write_idx[0] += 1
            idx = write_idx[0]
            payload = bytes(uc.mem_read(a1, a2))
            if fail_write == idx:
                uc.reg_write(UC_ARM64_REG_X0, (-5) & 0xFFFFFFFFFFFFFFFF)
                return
            if short_write == idx:
                uc.reg_write(UC_ARM64_REG_X0, max(0, a2 - 1))
                return
            if unseen_write == idx:
                old = proc.read(a3, a2)
                for k, b in enumerate(old):
                    unseen[a3 + k] = b
                uc.reg_write(UC_ARM64_REG_X0, a2)
                return
            n = proc.write(a3, payload)
            res.writes.append((a3, a2, payload))
            uc.reg_write(UC_ARM64_REG_X0, n)
        elif nr == 175:  # geteuid
            uc.reg_write(UC_ARM64_REG_X0, 0)
        else:
            res.bad = f"unexpected syscall {nr}"
            uc.emu_stop()

    mu.hook_add(UC_HOOK_INTR, on_intr)
    try:
        for fn in init_fns:
            mu.reg_write(UC_ARM64_REG_SP, STACK + 0xF0000)
            mu.reg_write(UC_ARM64_REG_X30, STOP)
            mu.emu_start(fn, STOP, count=2000000)
    except Exception as exc:
        res.fault = str(exc)
    res.text = out_buf.decode("utf8", "replace")
    return res


def run_elf_suite(design, libs, mpr_bytes, maps_text=DEFAULT_MAPS):
    fails, n = [], [0]

    def check(cond, text):
        n[0] += 1
        print(("PASS  " if cond else "FAIL  ") + text)
        if not cond:
            fails.append(text)

    template = MprProcess(mpr_bytes, maps_text)
    BASE = template.base
    code_sites = [(int(s["va"], 16), bytes.fromhex(s["stock"]), bytes.fromhex(s["new"])) for s in design["sites"]]
    data_sites = [(int(s["va"], 16), bytes.fromhex(s["stock"]), bytes.fromhex(s["new"])) for s in design["data_sites"]]
    all_sites = code_sites + data_sites
    g_va, g_len = int(design["guard"]["va"], 16), design["guard"]["len"]
    dguards = [(int(dg["va"], 16), dg["len"]) for dg in design["data_guards"]]

    def fresh():
        return template.clone()

    def memory_is(proc, applied_vas):
        want = {}
        for pa in proc.written:
            want[pa] = bytearray(fresh().page(pa))
        for va, old, new in all_sites:
            if va in applied_vas:
                a = BASE + va
                pa = a & ~(PAGE - 1)
                want.setdefault(pa, bytearray(fresh().page(pa)))[a - pa:a - pa + len(new)] = new
        for pa in set(proc.written) | set(want):
            ref = want.get(pa, bytearray(fresh().page(pa)))
            if bytes(proc.page(pa)) != bytes(ref):
                return False
        return True

    ALL_VA = {va for va, _, _ in all_sites}

    # 1. check (36) on stock
    p = fresh()
    r = run_elf(libs[36], p)
    check(r.fault is None and not r.bad and outcome(r.text) == "ready" and not r.writes and not p.written,
          "check (W36) on stock: READY, no writes, only kit syscalls")
    check(r.opened_mem_flags == 0, "check opens /proc/self/mem read-only")

    # 2. apply (37) on stock
    p = fresh()
    r = run_elf(libs[37], p)
    check(r.fault is None and not r.bad and outcome(r.text) == "done", "apply (W37) on stock: DONE")
    check(r.opened_mem_flags == O_RDWR, "apply opens /proc/self/mem read-write")
    check(
        len(r.writes) == len(all_sites)
        and all(w[0] - BASE == s[0] and w[2] == s[2] and w[1] == len(s[2]) for w, s in zip(r.writes, all_sites)),
        "apply writes all 10 sites (2 code 4B, then 8 data 1B) in order",
    )
    check(memory_is(p, ALL_VA), "after apply every written page equals stock plus only the 10 sites")

    # 3. check (36) on applied + idempotent re-apply
    r = run_elf(libs[36], p)
    check(outcome(r.text) == "applied" and not r.writes, "check (W36) on applied: APPLIED, no writes")
    r = run_elf(libs[37], p)
    check(outcome(r.text) == "nothing to do" and not r.writes, "apply (W37) again: NOTHING TO DO")

    # 4. put back (38) + idempotent re-putback
    r = run_elf(libs[38], p)
    check(
        r.fault is None and not r.bad and outcome(r.text) == "done"
        and len(r.writes) == len(all_sites)
        and [w[0] - BASE for w in r.writes] == [s[0] for s in reversed(all_sites)],
        "put back (W38): DONE, all 10 sites written in reverse order (data first, then code)",
    )
    check(memory_is(p, set()), "after put back every written page equals stock")
    r = run_elf(libs[38], p)
    check(outcome(r.text) == "nothing to do" and not r.writes, "put back (W38) again: NOTHING TO DO")

    # 5. every single non-site byte in ELF header, code guard, and both data guards refused (both W37 and W38)
    site_bytes = {va + k for va, _, new in all_sites for k in range(len(new))}
    bad_list = []
    guard_runs = 0
    guard_ranges = [("ELF header", 0, 64), ("code guard", g_va, g_len)] + [
        (f"data guard {idx}", dva, dlen) for idx, (dva, dlen) in enumerate(dguards)
    ]
    for what, base_off, ln in guard_ranges:
        for k in range(ln):
            off = base_off + k
            if off in site_bytes:
                continue
            p_mut = fresh()
            a = BASE + off
            cur = p_mut.read(a, 1)
            p_mut.write(a, bytes([cur[0] ^ 0x10]))
            before = {pa: bytes(p_mut.page(pa)) for pa in p_mut.written}
            for lvl in (37, 38):
                r_mut = run_elf(libs[lvl], p_mut)
                guard_runs += 1
                if not (
                    r_mut.fault is None
                    and not r_mut.bad
                    and not r_mut.writes
                    and "nothing is written" in r_mut.text
                    and before == {pa: bytes(p_mut.page(pa)) for pa in p_mut.written}
                ):
                    bad_list.append((what, hex(off), lvl))
    check(
        not bad_list,
        f"apply and put back refuse when ANY 1 byte of ELF header, code guard, or data guards differs ({guard_runs} runs): {bad_list[:3]}",
    )

    # 6. cardspeed_off_fx30_v1 (V19) conflict check (0x103dc8 or 0x103e68 already NOPed)
    for v19_va in (0x103DC8, 0x103E68):
        p_v19 = fresh()
        p_v19.write(BASE + v19_va, bytes.fromhex("1f2003d5"))
        r36 = run_elf(libs[36], p_v19)
        r37 = run_elf(libs[37], p_v19)
        check(
            outcome(r36.text) == "not ready" and not r37.writes and "nothing is written" in r37.text,
            f"V19 site {v19_va:#x} NOPed -> W36 NOT READY and W37 refuses with 0 writes",
        )

    # 7. corrupted site refusal for all 10 sites
    for k, (va, old, new) in enumerate(all_sites):
        p_bad = fresh()
        p_bad.write(BASE + va, b"\xff" * len(new))
        r37 = run_elf(libs[37], p_bad)
        r38 = run_elf(libs[38], p_bad)
        check(not r37.writes and not r38.writes and "holds neither" in r37.text,
              f"site {k} ({va:#x}) holding unexpected bytes: apply & put back write nothing")

    # 8. write failures (fail_write, unseen_write, short_write) for every single write x apply & put back
    rb_ok = True
    for mode in ("fail_write", "unseen_write", "short_write"):
        for k in range(1, len(all_sites) + 1):
            p_rb = fresh()
            r_rb = run_elf(libs[37], p_rb, **{mode: k})
            if not (r_rb.fault is None and not r_rb.bad and outcome(r_rb.text) == "rolled back" and memory_is(p_rb, set())):
                rb_ok = False
            p_rb = fresh()
            run_elf(libs[37], p_rb)
            r_rb = run_elf(libs[38], p_rb, **{mode: k})
            if not (r_rb.fault is None and not r_rb.bad and outcome(r_rb.text) == "rolled back" and memory_is(p_rb, ALL_VA)):
                rb_ok = False
    check(rb_ok, "write failures (fail/unseen/short x 10 writes x apply & put back = 60 runs) all roll back cleanly")

    # 9. partial states for all 10 sites
    part_ok = True
    for va, old, new in all_sites:
        p_pt = fresh()
        p_pt.write(BASE + va, new)
        if outcome(run_elf(libs[36], p_pt).text) != "not ready":
            part_ok = False
        if outcome(run_elf(libs[37], p_pt).text) != "done" or not memory_is(p_pt, ALL_VA):
            part_ok = False
        p_pt = fresh()
        p_pt.write(BASE + va, new)
        if outcome(run_elf(libs[38], p_pt).text) != "done" or not memory_is(p_pt, set()):
            part_ok = False
    check(part_ok, "partial states across all 10 sites: W36 -> NOT READY, W37 completes, W38 restores stock")

    # 10. environment refusals
    p_env = fresh()
    r_env = run_elf(libs[37], p_env, fail_mem_open=True)
    check(not r_env.writes and not r_env.bad, "/proc/self/mem cannot be opened: nothing written")
    no_lib = "\n".join(l for l in maps_text.splitlines() if "libmpr.so" not in l) + "\n"
    r_env = run_elf(libs[37], fresh(), maps_override=no_lib)
    check(not r_env.writes and "not mapped" in r_env.text, "libmpr.so missing from maps: nothing written")
    moved_rx = "\n".join(l.replace(" 00000000 ", " 00001000 ", 1) if "libmpr.so" in l and " r-xp " in l else l for l in maps_text.splitlines()) + "\n"
    r_env = run_elf(libs[37], fresh(), maps_override=moved_rx)
    check(not r_env.writes, "libmpr.so text mapped at wrong file offset: nothing written")
    moved_rw = "\n".join(l.replace(" 002e2000 ", " 002e3000 ", 1) if "libmpr.so" in l and " rw-p " in l else l for l in maps_text.splitlines()) + "\n"
    r_env = run_elf(libs[37], fresh(), maps_override=moved_rw)
    check(not r_env.writes, "libmpr.so data mapped at wrong file offset: nothing written")
    no_rw = "\n".join(l for l in maps_text.splitlines() if not ("libmpr.so" in l and " rw-p " in l)) + "\n"
    r_env = run_elf(libs[37], fresh(), maps_override=no_rw)
    check(not r_env.writes, "libmpr.so data mapping missing: nothing written")
    r_env = run_elf(libs[37], fresh(), result_exists=True)
    check(not r_env.writes and not r_env.text, "result file already exists: library does nothing at all")

    return n[0], fails, p


def verify_applied_process_in_unicorn(mpr_path, libs):
    """Apply W37 in MprProcess, extract the exact modified libmpr.so bytes from MprProcess pages,
    execute RateCheck::GetMediaTransferRateInh in Unicorn, then put back with W38 and verify stock restored."""
    import build_cardspeed400_fx30 as B

    raw = bytearray(mpr_path.read_bytes())
    elf = ELFFile(mpr_path.open("rb"))

    proc = MprProcess(bytes(raw), DEFAULT_MAPS)
    r37 = run_elf(libs[37], proc)
    assert outcome(r37.text) == "done"

    patched_raw = bytearray(raw)
    for region_lo, region_hi, perms, foff, path in proc.regions:
        if not path.endswith("/libmpr.so"):
            continue
        for pa in range(region_lo, region_hi, PAGE):
            if pa in proc.pages:
                fo = foff + (pa - region_lo)
                chunk = bytes(proc.pages[pa])
                take = min(len(chunk), len(patched_raw) - fo)
                if take > 0:
                    patched_raw[fo:fo + take] = chunk[:take]

    mu_p, img_p, fsys_p, mc_p = B.load_libmpr_into_unicorn(bytes(patched_raw), elf, patched=False)
    checks = [
        (240, 3, 0, 0, 46, 9, 0, 6, 0),
        (240, 3, 0, 5, 46, 9, 0, 6, 0),
        (240, 3, 0, 10, 51, 7, 0, 6, 0),
        (240, 3, 0, 9, 15, 1, 0, 6, 0),
        (240, 3, 0, 9, 20, 2, 0, 6, 0),
        (240, 3, 0, 9, 16, 3, 0, 6, 0),
        (480, 4, 0, 9, 16, 3, 0, 6, 0),
        (80, 3, 0, 9, 15, 1, 0, 6, 0x2000),
        (240, 3, 0, 9, 19, 5, 0, 6, 0x4000),
        (480, 4, 0, 9, 19, 5, 0, 6, 0x4000),
        (480, 4, 0, 9, 17, 7, 0, 6, 0x4000),
        (480, 4, 1, 9, 15, 1, 0, 120, 0x8000),
        (720, 4, 0, 9, 17, 7, 0, 6, 0),
    ]
    for crate, ctype, cap, codec, vq, fps, dual, snq_fps, want in checks:
        got, _ = B.eval_rate_check(mu_p, img_p, fsys_p, mc_p, crate, ctype, cap, codec, vq, fps, dual, snq_fps)
        assert got == want, f"W37-applied libmpr.so (rate={crate}, codec={codec}, vq={vq}): got {got:#x}, want {want:#x}"

    r38 = run_elf(libs[38], proc)
    assert outcome(r38.text) == "done"
    restored_raw = bytearray(raw)
    for region_lo, region_hi, perms, foff, path in proc.regions:
        if not path.endswith("/libmpr.so"):
            continue
        for pa in range(region_lo, region_hi, PAGE):
            if pa in proc.pages:
                fo = foff + (pa - region_lo)
                chunk = bytes(proc.pages[pa])
                take = min(len(chunk), len(restored_raw) - fo)
                if take > 0:
                    restored_raw[fo:fo + take] = chunk[:take]
    assert bytes(restored_raw) == bytes(raw), "W38 did not restore exact stock libmpr.so bytes"
    mu_r, img_r, fsys_r, mc_r = B.load_libmpr_into_unicorn(bytes(restored_raw), elf, patched=False)
    for vq, fps in ((15, 1), (16, 3), (20, 2)):
        got, _ = B.eval_rate_check(mu_r, img_r, fsys_r, mc_r, 480, 4, 0, 9, vq, fps, 0, 6)
        assert got == 0x4000, f"restored stock vq={vq} on V60: got {got:#x}, want 0x4000"
    print(f"PASS  W37-applied and W38-restored libmpr.so verified end-to-end in Unicorn ({len(checks)} functional cases + exact byte restore)")


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if len(args) < 4:
        raise SystemExit("usage: emu_cs400_fx30.py DESIGN_JSON LIB36 LIB37 LIB38 [LIBMPR_SO]")
    design = json.loads(Path(args[0]).read_text(encoding="utf8"))
    libs = {36: args[1], 37: args[2], 38: args[3]}
    mpr_path = Path(args[4]) if len(args) >= 5 else None
    mpr_bytes = mpr_path.read_bytes() if mpr_path else sparse_libmpr_from_design(design)
    n_checks, fails, _ = run_elf_suite(design, libs, mpr_bytes)
    print(f"{design['design']}: {n_checks} ELF checks, {len(fails)} failed")
    if fails:
        raise SystemExit(1)
    if mpr_path:
        verify_applied_process_in_unicorn(mpr_path, libs)
    print(f"{design['design']}: all checks passed (OFFLINE-EMULATED ONLY)")


if __name__ == "__main__":
    main()
