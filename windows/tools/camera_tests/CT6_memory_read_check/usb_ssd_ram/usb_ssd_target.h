/* Per-target verified offsets for ILME-FX30 (Ver. 6.01).
 * libInfraMediaCommon.so SHA-256: 1ddec7e4d903eaca7cdc7901936b99a9bf97bc52f67259cd3ebb3ee60620b40b
 * libInfraMediaConfig.so SHA-256: 483548d53dfbe941b6e66486d8d18ee3930bfd726fa524aa73a0ca6ac275c486
 */
#pragma once
#include <stdint.h>

#define TARGET_LABEL                   "FX30 6.01"
#define TARGET_DAEMON_NAME             "fx30_usb_ssd_ram"
#define TARGET_LOG_PATH                "/tmp_wbshd/usb_ssd_ram.log"
#define TARGET_LOCK_PATH               "/tmp_wbshd/usb_ssd_ram.lock"
#define TARGET_BIN_PATH                "/tmp_wbshd/fx30_usb_ssd_ram"

/* Dual-slot body: redirect Slot 2 (0x1010 -> /nondev/rm2), keep Slot 1 (0x1000) untouched. */
#define TARGET_MEDIA_ID                0x1010u
#define TARGET_SLOT1_ID                0x1000u
#define TARGET_SLOT_FALLBACK           "/nondev/rm2"
#define TARGET_REQUIRE_DISTINCT_SLOT1  1
#define TARGET_SLOT_DESC               "Slot 2"

/* Tally IPC queue not independently verified on FX30 6.01: disabled. */
#define TARGET_HAS_VERIFIED_TALLY      0

/* libInfraMediaConfig.so */
#define MCFG_SINGLETON_PTR_OFF         0x0001c478ULL /* InfraMediaConfigMcmd::mp_infraIns */

/* libInfraMediaCommon.so */
#define MCMN_DEVINFO_PTR_OFF           0x00072520ULL
#define MCMN_DEVINFO_CNT_OFF           0x0007250cULL
#define MCMN_FN_SCSI_OPEN_OFF          0x0003e4f8ULL
#define MCMN_FN_RM_OPEN_OFF            0x0003ba2cULL

/* Byte-verified 5-instruction RAM patch inside mcmn_drv_scsi_open -> "/dev/sda" @ 0x4e097 */
#define MCMN_PATCH_ADRP_OFF            0x0003e564ULL
#define MCMN_PATCH_ADRP_ORIG           0xf9403660u
#define MCMN_PATCH_ADRP_NEW            0x90000096u /* adrp x22, #0x4e000 */

#define MCMN_PATCH_ADD_OFF             0x0003e570ULL
#define MCMN_PATCH_ADD_ORIG            0xf9400016u
#define MCMN_PATCH_ADD_NEW             0x91025ed6u /* add x22, x22, #0x97 ("/dev/sda") */

#define MCMN_PATCH_XFER_OFF            0x0003e6f8ULL
#define MCMN_PATCH_XFER_ORIG           0xd2a00040u
#define MCMN_PATCH_XFER_NEW            0xd2a00200u /* mov x0, #0x100000 (1 MB DMA) */

#define MCMN_PATCH_SPD_OFF             0x0003e708ULL
#define MCMN_PATCH_SPD_ORIG            0x52800061u
#define MCMN_PATCH_SPD_NEW             0x52805a01u /* mov w1, #0x2d0 (V90 720 Mbps) */

#define MCMN_PATCH_TYPE_OFF            0x0003e730ULL
#define MCMN_PATCH_TYPE_ORIG           0x52906000u
#define MCMN_PATCH_TYPE_NEW            0x52904040u /* mov w0, #0x8202 (SDXC) */
