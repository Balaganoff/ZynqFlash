# Linux/DT кандидат для SDRDMA

## База

Загружен официальный AMD/Xilinx Linux tag `xlnx_rebase_v5.15_LTS_2022.2`.
Tag commit: `19984dd147fa7fbb7cb14b17400263ad0925c189` (tagger отмечает tag как
final release). Он задаёт Linux 5.15.36; совпадает с физически запущенным
`5.15.36-xilinx-v2022.2`. Источник находится в
`research/sources/linux-xlnx-2022.2/`.

Базовая конфигурация взята из сохранённого `research/initial-audit/kernel.config`
работавшей WebSDR-системы, затем прогнана через `olddefconfig` в отдельном
`build/stage5/kernel/`. Это сохраняет исходный набор драйверов PS и архитектуру
ядра; новый Buildroot userspace не используется как замена старому kernel config.
Проверенный kernel release string: `5.15.36-xilinx-v2022.2`.

В конфигурации включены ARMv7/SMP, `ARCH_ZYNQ`, modules, MMC/SDHCI, Zynq GEM,
SPI/spidev, GPIO, USB, Xilinx watchdog, XADC/IIO, FPGA manager/region, PL330,
Xilinx DMA и CMA 16 MiB. SDRDMA — отдельный out-of-tree driver; его нет среди
mainline/Xilinx tree drivers. Он не появляется автоматически от включения
`CONFIG_XILINX_DMA`.

## DT

Проверенный исходный WebSDR tree снимок и физически запущенный RAM FIT описывают
память `<0 0x40000000>` (1 GiB), SDR reserved `0x1f400000..0x1f5fffff` (2 MiB,
`no-map`) и `openzynqsdr` с SPI GIC hwirq 29/30/31, edge-rising. В новом DT надо
сохранить реально проверенные PS UART, GEM0/PHY, SDHCI, GPIO, USB, SPI, FPGA
manager/region и clocks; отключить PL353 NAND в RAM test; добавить явную ссылку
`memory-region` для SDR capture buffer, не меняя base/размер без HDL-основания.
Собранный Stage 2 FIT остаётся отдельным, неизменённым rollback образом.

Пока нет boardspecific XSA/HDL source, нельзя пересоздавать PS7 clocks/pins
«из эталонной ZedBoard» или менять PL clocks. Надёжная база для candidate DT —
экспортированная/сохранённая фактическая WebSDR DT, а не generic zynq defconfig.

## Сборка

- Output: `build/stage5/kernel/` (полностью отдельно от Stage 2/QEMU/Buildroot).
- Toolchain: существующий Bootlin ARMv7 hard-float GCC 15.3.0, manifest в
  `reports/BUILDROOT_STAGE2.md`.
- Linux host dependency `bc` уже есть в `build/host-tools/bin`; к системной
  установке пакетов не прибегали.
- Первая попытка остановилась до компиляции из-за отсутствия `bc`; повторная
  сборка с локальным host-tools PATH компилирует `zImage` и `dtbs`. GCC 15 даёт
  предупреждения при старом kernel source. Итоговый exit code, артефакты,
  toolchain metadata и хэши будут добавлены после окончания процесса.

## Ограничения до physical boot

1. Убедиться, что build завершился без ошибок и zImage прошёл ARM/ELF checks.
2. Собрать WebSDR DTB из исходного flattened DT и проверить его `dtc` roundtrip;
   сравнить ключевые MMIO, clocks, IRQ, RAM/reserved-memory с Stage 2 DT.
3. Проверить initramfs/rootfs и SSH network config отдельно.
4. Проверить адрес загрузки U-Boot против 1 GiB map/reserved ranges; после
   пересечения kernel+initramfs+FDT запускать только RAM FIT по прежней
   проверенной TFTP процедуре. Не сохранять env и не писать на NAND/SD.
5. Первым аппаратным образом запускать только IRQ diagnostic, не старый SDRDMA
   capture module и не передатчик.

Критерии и фактический результат сборки/аппаратного теста будут зафиксированы
ниже после выполнения; этот документ не утверждает, что новый kernel уже запущен.

## DT compiler roundtrip

Исходный flattened `research/stage2/ram-boot.dts` компилируется локальным
`dtc 1.8.1`, но выдаёт предупреждения о generated unit names, phandle/clock
references и `spidev` unit address. Полученный
`build/stage5/fit/websdr-stage5-dtc-roundtrip.dtb` имеет SHA256
`464e7831666388523ee8a6c7c87c5275480388f9f061153634ba01dda3c8a2ed` и не
byte-identical к уже физически проверенному `build/stage2/ram-boot/websdr-ram.dtb`
(`dc6d90face1eccf8bd4568e6d672a222336e01aaf73fe8af5f8c52a95119cc14`). Поэтому
roundtrip артефакт не назначается boot candidate. Для первой диагностики
предпочтительно повторно использовать точный проверенный Stage 2 DTB; новый
board DTS требует устранить warnings и сравнить весь resolved tree до FIT.

## Stage 5 build result (2026-11-04)

- Official Xilinx kernel source: `xlnx_rebase_v5.15_LTS_2022.2`, commit
  `19984dd147fa7fbb7cb14b17400263ad0925c189`, Linux release
  `5.15.36-xilinx-v2022.2`.
- ARM `zImage` built successfully at
  `build/stage5/kernel/arch/arm/boot/zImage` (4,558,992 bytes), SHA256
  `b417e867dfc3e8a99466ec497a34f6b9ed46b669aa2b021422db797489ca047d`.
- Build config is based on the captured board kernel configuration, then
  `olddefconfig`; source/config and resulting hashes are documented in the
  revision manifest and prior sections. Config retains SMP, Zynq, FPGA manager,
  MMC/GEM/GPIO/USB/watchdog, PL330/Xilinx DMA and CMA. `CONFIG_MODVERSIONS=y`.
- Full `make modules` completed to generate `Module.symvers` (580 KiB); the
  earlier external-module attempt correctly failed because this file and
  `scripts/module.lds` did not yet exist. Rebuilding the external module then
  completed without unresolved-symbol warnings.
- Exact known-good Stage 2 DTB was reused (SHA256
  `dc6d90face1eccf8bd4568e6d672a222336e01aaf73fe8af5f8c52a95119cc14`). The
  dtc roundtrip DTB remains excluded because it differs and warns.
- Candidate FIT and its component hashes are in
  `build/stage5/fit/SHA256SUMS`. FIT SHA256:
  `5504554c220214f5373f897bc263b240294ec7d4a8b8ca9b5dc4b5d6534799f6`.
  `mkimage -l`, extracted subimage hashes, and `sha256sum -c` pass. Its kernel
  load/entry remain `0x00200000`; TFTP address is planned as `0x08000000`, as
  in the successful Stage 4 transfer. NAND remains disabled in the exact
  previously booted DT.
- **Historical pre-boot constraint:** this host session initially ran as user `alex`; `sudo -n`
  is unavailable, and the existing root-only UDP/69 server is fixed to the
  Stage 2 FIT. A Stage 5-only root/read-only server is prepared at
  `tools/tftp_stage5_readonly_server.py`. It serves exactly one filename after
  checking the pinned FIT SHA256, rejects uploads/wrong requests, and logs
  transfers to `logs/stage5-tftp.jsonl`. It has not been started because root
  privileges are not available noninteractively.
- The board was subsequently booted into the Stage 5 candidate from RAM at
  `192.168.1.53`; current post-reset verification is recorded below. No NAND or
  SD programming was performed.

### UART/network preflight (historical; followed by successful RAM boot below)

Stage 5 reboot reached FSBL/U-Boot and then stopped at `Zynq>` via UART. U-Boot
reports 512 MiB while the previously running Buildroot Linux reports 1 GiB;
`0x08000000` remains within both. Environment CRC is invalid/defaults used, so
volatile `ipaddr=192.168.1.59` and `serverip=192.168.1.51` were set; the server
ping succeeded. The first TFTP attempt occurred after the listener's old
90-second idle timeout and transferred no bytes. The listener timeout was
extended to 900 s; the candidate image was subsequently transferred and booted
successfully as documented below. No NAND/SD writes or FPGA programming occurred.

## Physical boot confirmation and recovery state

The rebuilt kernel and exact known-good Stage 2 DTB booted successfully from
RAM over TFTP. U-Boot verified all FIT hashes. SSH confirmed 1 GiB, two CPUs,
CMA 16 MiB, RAM rootfs and working GEM/Dropbear; NAND remained disabled in DT.
The first read-only IRQ/snapshot modules ran. A later experimental queued-driver
unload caused an oops due to a misc-device drvdata bug. That bug was fixed and
the corrected module was physically re-tested, including clean load/unload and
a 60-second stream. No storage was programmed.

### Recovery update

The physical Reset button restored UART access. FSBL and U-Boot reached the
expected prompts; U-Boot's environment CRC remains invalid/default. Volatile
network variables were set, host ping passed, and no environment was saved. The
Stage 5 RAM FIT was then booted. After the latest operator reset, UART and SSH
confirmed Linux 5.15.36 with 1 GiB RAM and the read-only stream module unloaded.
Its ephemeral host key was verified through UART. NAND and SD remain unmodified.

### Corrected queued-driver verification

After the misc-device drvdata fix, the read-only stream module loaded, bound the
`openzynqsdr` node, and unloaded cleanly. A fresh-counter 60-second capture
received 5,760 frames at 96.06 frames/s with zero sequence gaps, zero unstable
copies and zero ring drops. The module's stats showed IRQ virq 52 / GIC hwirq 61;
CPU busy time was 0.56% across both CPUs. The system was then left with that
module unloaded. See `reports/SDRDMA_PHYSICAL_TEST.md` for artifacts and caveats.
