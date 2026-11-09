# Stage 14 implementation and hardware validation

Working release: 0.3.0.dev0. Final 0.3.0 tag is withheld until the required
Linux and SDR installation/cold-boot sequence has completed.

## Verified

- V1.3 Stage 13 cold NAND boot, without SD, is the baseline.
- BusyBox PID 1 re-exec into RAM, strict SSH reconnection, old UBIFS unmount
  and UBI detach were physically tested. Initial nested /tmp/var issues were
  diagnosed and fixed. The corrected automatic transition remains to be
  exercised in the Linux-to-SDR transaction.
- The new backup engine acquired all four exposed MTDs, including OOB, physical
  ioctl bad-block maps and checksummed manifests. All 256 MiB are covered on
  V1.3; backups are local-only under backups/stage14/.
- Linux package was physically installed by the new flash command. Kernel/DTB
  ECC-aware readback and pre-mount logical UBIFS readback hashes matched.
- Linux automatically rebooted from NAND with SD absent. Root was ubi0:rootfs,
  SSH worked, no eRadioSDR binary/service existed, and runtime installation
  metadata reported variant linux.
- A V1.2 Linux package was submitted with --apply against V1.3. Measured RAM
  mismatch stopped the command with exit 2, before backup or any write.
- Eight new offline tests plus the legacy suite passed locally. The published
  feature branch passed GitHub Actions on Python 3.10 and 3.12:
  https://github.com/Balaganoff/ZynqFlash/actions/runs/42679919467
- Initial Stage 14 source snapshot is published privately on
  feature/stage14-zynqflash-0.3, commit bf90845b4b60bb3b8933a21ccf0e02c2c70c1039.

## Current physical state

The owner was asked to cold-cycle V1.3 with SD still absent. Linux was sent
clean sync/poweroff; UART capture is waiting in
logs/stage14-linux-cold-boot.bin. No cold-boot trace has arrived yet.
The SDR firmware package has been built and checked; its NAND installation is
pending the sequential Linux cold-boot test. No claim of completed Stage 14
or an SDR cold boot is made.

## Remaining validation

1. Capture Linux cold NAND boot and strict SSH, including the persisted probe.
2. Automatically transition Linux to RAM and install SDR through ZynqFlash.
3. Prove SDR NAND boot, SSH, HTTP main/admin, WebSocket, persisted configuration,
   reboot and cold boot.
4. Send final fixes/reports to private GitHub and verify final commit CI.
5. Create 0.3.0 only when the required physical tests pass.

## Explicit limits

V1.2 is read-only throughout this stage. Its profile/build support is software
implemented, not a claim of Stage 14 physical writing on that reference.
Factory NAND boot chain is preserved and checked against package reference;
BootROM/FSBL/U-Boot replacement and full erased-bootloader recovery are not
qualified. SD staging and UART RAM-boot code are implemented, but their newly
built recovery FIT has not been physically qualified. Bad-block relocation
recovery is refused; zero-map snapshot recovery uses ECC-aware main bytes and
skips all-FF pages. ADC/RF remains unverified; SDR uses SOFTWARE TEST SOURCE.

Further independent work while the physical cold-cycle step was pending:

- Replaced the argument-only menu with guided target/profile/package/config
  prompts, flash plan preview, recovery selection and log viewing.
- Added exact installed boot-image compatibility checking before mutation and
  preservation checking for V1.2's verified read-only bootstrap page.
- Rechecked ECC failure counters after full backup acquisition.
- Added source-build kernel module caching and installed workspace discovery.
- Local regression suites: 16 legacy tests and 8 Stage 14 tests passed.
- Read-only inspection of V1.2 was attempted but returned no route to host;
  no command executed on that reference.
