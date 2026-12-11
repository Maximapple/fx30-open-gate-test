#!/bin/bash
# Build the FX30 6.01 write libraries from the A7 IV helper's source (helper/readcheck.c), with this build's tables and constants
# (FX30 port, 2026-11-26). Run gen_fx30_write.py first.
# usage: build_fx30_write.sh        (writes libJit_fx30_<step>.so into this folder and prints SHA-256, size, step)
# Flags are those of helper/rebuild.sh. Differences from an A7 IV build: the headers of gen_fx30_write.py, the FX30 6.01 libsencore.so to link
# against, and these constants (modding/FX30_PORT.md):
#   L5/L6    IMAGER 0x13bd0d8 (0x8e5838 returns it; = A7 IV 0x8981f2), drive-parameter pointer at control +0x690 (the constructor block
#            0x8e78bc stores it at 0x8e79e2, where the A7 IV's stores +0x684), stored record 0x160 bytes (0x8e8800). The header sets MULTI_REC:
#            five stored records (0x820, 0x880, 0x890, 0x8c0, 0x8d0), each in an NTSC and a PAL variant. Design ogsq_fx30_v2 (v1 left
#            the sensor's window registers, the register matrix's column 1, stock: three cameras, 2026-11-25/26).
#   L19/L20, N19/N20, P29/P30   av-cam.bin at physical 0x401000000 (kemco: memrsv=0x01000000@0x401000000:ex, as the FX3)
# Steps: L = open gate (5/6 sensor side, 16/17 output size, 19/20 encoder side with the MP4 header heights), N19/N20 = the encoder side
# without the heights (--no-meta), S = the rear screen and De-Squeeze Display words (16/17), P = the optional playback decoder (29/30).
# No L13/L14: the FX30's stock raw write buffer unit holds the 3976-row stage (modding/FX30_PORT_DMM_SIZE.md).
set -e
H="$(cd "$(dirname "$0")" && pwd)"
if [ -n "${FX30_LIBSENCORE:-}" ]; then
  SEN="$FX30_LIBSENCORE"
else
  SEN="$H/../../../work/extracted/fx30_601/0700_part_image/dev/nflasha15/lib/libsencore.so"
fi
if [ -n "${ZIG_PYTHON:-}" ]; then
  PY="$ZIG_PYTHON"
elif [ -x "$H/../../../work/venv_zig/Scripts/python.exe" ]; then
  PY="$H/../../../work/venv_zig/Scripts/python.exe"
else
  PY="python3"
fi
cd "$H/../helper"
CC=("$PY" -m ziglang cc -target aarch64-linux-gnu -std=gnu11 -O1 -Wall -Wextra -Werror -fPIC -shared -nostdlib -ffreestanding
    -fno-stack-protector -fno-builtin -fno-asynchronous-unwind-tables -Wl,-soname,libJit.so -Wl,--no-undefined -Wl,-z,now -g0 -s -Wl,-z,max-page-size=4096)
MODE="${1:-}"
if [ -z "$MODE" ]; then
for L in 5 6; do
  "${CC[@]}" -DLEVEL=$L '-DSITES_H="expected_sites_ogsq_fx30_v2.h"' '-DDESIGN_LABEL="ogsq_fx30_v2"' -DIMAGER=0x13bd0d8UL -DCTRL_DRVPARAM=0x690U -DREC=0x160U \
    readcheck.c "$SEN" -o "$H/libJit_fx30_L$L.so"
done
for L in 5 6; do     # B5/B6: the sensor design's variant B (the LC and read-out values of the repo's issue 1), for an A/B test
  "${CC[@]}" -DLEVEL=$L '-DSITES_H="expected_sites_ogsq_fx30_v2b.h"' '-DDESIGN_LABEL="ogsq_fx30_v2b"' -DIMAGER=0x13bd0d8UL -DCTRL_DRVPARAM=0x690U -DREC=0x160U \
    readcheck.c "$SEN" -o "$H/libJit_fx30_B$L.so"
done
for L in 16 17; do
  "${CC[@]}" -DLEVEL=$L '-DWORDS_H="expected_words_outsz2560_fx30_v1.h"' readcheck.c "$SEN" -o "$H/libJit_fx30_L$L.so"
  "${CC[@]}" -DLEVEL=$L '-DWORDS_H="expected_words_lcd32dsq_fx30_v1.h"' readcheck.c "$SEN" -o "$H/libJit_fx30_S$L.so"
done
for L in 19 20; do
  "${CC[@]}" -DLEVEL=$L '-DMP_H="expected_mp_ogfile2560_hs_s_fx30_v2.h"' -DAVCAM_PHYS=0x401000000UL readcheck.c -o "$H/libJit_fx30_L$L.so"
  "${CC[@]}" -DLEVEL=$L '-DMP_H="expected_mp_ogfile2560_hs_s_fx30_v1.h"' -DAVCAM_PHYS=0x401000000UL readcheck.c -o "$H/libJit_fx30_N$L.so"
done
# 5.7K (2026-11-28): the A7 IV's real 5760x3840 state on the FX30. K5/K6 = og57n_fx30_v1 (ogsq_fx30_v2 with the first-stage picture at
# 5760x3840; the same five stored records, NTSC or PAL); K16/K17 = og57cp_fx30_v1 (four scaler units, the 0x43f output buffer, the output size
# 5760x3840), in L16's place; K19/K20 = ogfile57r300m1_fx30_v4 (two encoder cores, 300 Mbps on the 100M settings, I and P pictures only, the
# HEVC edit list at 0, the MP4 headers at 5760x3840); M19 = ogfile57r300m1_fx30_v3 (the same without the MP4 size: --no-meta; put back by K20).
for L in 5 6; do
  "${CC[@]}" -DLEVEL=$L '-DSITES_H="expected_sites_og57n_fx30_v1.h"' '-DDESIGN_LABEL="og57n_fx30_v1"' -DIMAGER=0x13bd0d8UL -DCTRL_DRVPARAM=0x690U -DREC=0x160U \
    readcheck.c "$SEN" -o "$H/libJit_fx30_K$L.so"
done
for L in 16 17; do
  "${CC[@]}" -DLEVEL=$L '-DWORDS_H="expected_words_og57cp_fx30_v1.h"' readcheck.c "$SEN" -o "$H/libJit_fx30_K$L.so"
done
for L in 19 20; do
  "${CC[@]}" -DLEVEL=$L '-DMP_H="expected_mp_ogfile57r300m1_fx30_v4.h"' -DAVCAM_PHYS=0x401000000UL readcheck.c -o "$H/libJit_fx30_K$L.so"
done
"${CC[@]}" -DLEVEL=19 '-DMP_H="expected_mp_ogfile57r300m1_fx30_v3.h"' -DAVCAM_PHYS=0x401000000UL readcheck.c -o "$H/libJit_fx30_M19.so"
for L in 29 30; do
  "${CC[@]}" -DLEVEL=$L '-DAD_H="expected_ad_avdec8k_fx30_v1.h"' -DAVCAM_PHYS=0x401000000UL readcheck.c -o "$H/libJit_fx30_P$L.so"
done
fi
if [ -z "$MODE" ] || [ "$MODE" = "--only-ddxbase" ]; then
# Open-gate dead/hot-pixel fix (ddxbase_fx30_v1): read-only check (E15), cave (D16/D17), single atomic commit word (E16/E17).
"${CC[@]}" -Wno-unused-function -Wno-unused-const-variable -Wno-unused-variable -DDUMP=0 \
  -I "$H/../helper" -I "$H" "$H/ddxbase_check.c" "$SEN" -o "$H/libJit_fx30_E15.so"
for L in 16 17; do
  "${CC[@]}" -DLEVEL=$L '-DWORDS_H="expected_words_ddxbase_fx30_cave_v1.h"' readcheck.c "$SEN" -o "$H/libJit_fx30_D$L.so"
  "${CC[@]}" -DLEVEL=$L '-DWORDS_H="expected_words_ddxbase_fx30_commit_v1.h"' readcheck.c "$SEN" -o "$H/libJit_fx30_E$L.so"
done
fi
if [ -z "$MODE" ] || [ "$MODE" = "--only-ibisroll" ]; then
# 4-Axis Anamorphic IBIS Roll Lock (ibisroll_fx30_v1): apply (I16), put back (I17).
for L in 16 17; do
  "${CC[@]}" -DLEVEL=$L '-DWORDS_H="expected_words_ibisroll_fx30_v1.h"' readcheck.c "$SEN" -o "$H/libJit_fx30_I$L.so"
done
fi
if [ -z "$MODE" ] || [ "$MODE" = "--only-awb" ]; then
# FX2-style AWB Priority tuning (awb_fx2_fx30_v1): check (A15), apply (A16), put back (A17).
"${CC[@]}" -I "$H/../helper" -I "$H" '-DCHECK_H="expected_awb_check_fx30_v1.h"' '-DCHECK_DESIGN="awb_fx2_fx30_v1"' \
  "$H/cp_words_check.c" "$SEN" -o "$H/libJit_fx30_A15.so"
for L in 16 17; do
  "${CC[@]}" -DLEVEL=$L '-DWORDS_H="expected_words_awb_fx2_fx30_v1.h"' readcheck.c "$SEN" -o "$H/libJit_fx30_A$L.so"
done
fi
if [ -z "$MODE" ] || [ "$MODE" = "--only-lens-af" ]; then
# Erlla Method 05 lens AF bypass (lens_af_bypass_fx30_v1): check (T15), apply (T16), put back (T17).
"${CC[@]}" -I "$H/../helper" -I "$H" '-DCHECK_H="expected_lens_af_check_fx30_v1.h"' '-DCHECK_DESIGN="lens_af_bypass_fx30_v1"' \
  "$H/cp_words_check.c" "$SEN" -o "$H/libJit_fx30_T15.so"
for L in 16 17; do
  "${CC[@]}" -DLEVEL=$L '-DWORDS_H="expected_words_lens_af_bypass_fx30_v1.h"' readcheck.c "$SEN" -o "$H/libJit_fx30_T$L.so"
done
fi
if [ -z "$MODE" ] || [ "$MODE" = "--only-pal25" ]; then
# PAL 25p HEVC 4:2:2 10-bit (pal25_hevc_422_fx30_v1): check (H36), apply (H37), put back (H38).
for L in 36 37 38; do
  "${CC[@]}" -DLEVEL=$L '-DMP_H="expected_mp_pal25_hevc_422_fx30_v1.h"' pal25_hevc_422.c -o "$H/libJit_fx30_H$L.so"
done
fi
if [ -z "$MODE" ] || [ "$MODE" = "--only-ogfilesih" ]; then
# XAVC S-I 4K HEVC All-I 3840x2560 (ogfilesih2560_fx30_v1): apply (X19), put back (X20).
for L in 19 20; do
  "${CC[@]}" -DLEVEL=$L '-DMP_H="expected_mp_ogfilesih2560_fx30_v1.h"' -DAVCAM_PHYS=0x401000000UL readcheck.c -o "$H/libJit_fx30_X$L.so"
done
fi
if [ -z "$MODE" ] || [ "$MODE" = "--only-nrmenu" ]; then
# Video NR native menu + Custom Key + 2560p playback classifier (nrmenu_fx30_v1, v2 async): check (C36), apply (C37), put back (C38).
for L in 36 37 38; do
  "${CC[@]}" -DLEVEL=$L '-DPB_H="expected_pb_nrmenu_fx30_v1.h"' readcheck.c -o "$H/libJit_fx30_C$L.so"
done
fi
cd "$H"
hash_file() {
  if command -v sha256sum >/dev/null 2>&1; then sha256sum "$1" | cut -d' ' -f1; else shasum -a 256 "$1" | cut -d' ' -f1; fi
}
if [ "$MODE" = "--only-ddxbase" ]; then
  for N in E15 D16 D17 E16 E17; do echo "$(hash_file libJit_fx30_$N.so) $(wc -c < libJit_fx30_$N.so | tr -d ' ') $N"; done
elif [ "$MODE" = "--only-ibisroll" ]; then
  for N in I16 I17; do echo "$(hash_file libJit_fx30_$N.so) $(wc -c < libJit_fx30_$N.so | tr -d ' ') $N"; done
elif [ "$MODE" = "--only-awb" ]; then
  for N in A15 A16 A17; do echo "$(hash_file libJit_fx30_$N.so) $(wc -c < libJit_fx30_$N.so | tr -d ' ') $N"; done
elif [ "$MODE" = "--only-lens-af" ]; then
  for N in T15 T16 T17; do echo "$(hash_file libJit_fx30_$N.so) $(wc -c < libJit_fx30_$N.so | tr -d ' ') $N"; done
elif [ "$MODE" = "--only-pal25" ]; then
  for N in H36 H37 H38; do echo "$(hash_file libJit_fx30_$N.so) $(wc -c < libJit_fx30_$N.so | tr -d ' ') $N"; done
elif [ "$MODE" = "--only-ogfilesih" ]; then
  for N in X19 X20; do echo "$(hash_file libJit_fx30_$N.so) $(wc -c < libJit_fx30_$N.so | tr -d ' ') $N"; done
elif [ "$MODE" = "--only-nrmenu" ]; then
  for N in C36 C37 C38; do echo "$(hash_file libJit_fx30_$N.so) $(wc -c < libJit_fx30_$N.so | tr -d ' ') $N"; done
else
  for N in L5 L6 B5 B6 L16 L17 L19 L20 N19 N20 S16 S17 P29 P30 K5 K6 K16 K17 K19 K20 M19 E15 D16 D17 E16 E17 I16 I17 A15 A16 A17 T15 T16 T17 H36 H37 H38 X19 X20 C36 C37 C38; do echo "$(hash_file libJit_fx30_$N.so) $(wc -c < libJit_fx30_$N.so | tr -d ' ') $N"; done
fi
