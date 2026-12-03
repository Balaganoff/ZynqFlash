"""Prepare an offline SD installer from source-build and licensed inputs."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

from . import builder, firmware
from .engines.nand import LEGACY_V12_SCRIPT_SHA256, check_images
from .initramfs import create
from .legacy_fit import compatible_fit
from .manifest import sha256_file
from .profile import BoardProfile
from .sd_installer import BOARD, SUPPORTED_BOARDS, load_catalog, v12_factory_profile
from .storage import apply_profile_partitions

SD_BOOT_SHA256 = "7b07d3b6cad1e5644debfcad2142e97dfd94fbb3560e32add1c9d4979dbaeb75"
V12_SD_BOOT_SHA256 = "b92e87d63074471697633ce3598d20e3d4553a5c0638a00042413c054d634d20"
OPTIONS = (
    ("sdr", "Linux + SDR", "Linux, WebSDR, FPGA eRadioSDR v0911, драйвер АЦП, веб-приёмник и SSH.", "sdr"),
    ("minimal", "Minimal Linux", "Минимальная Linux-система, сеть, SSH и базовые системные службы.", "linux"),
    ("developer", "Linux + Developer", "Linux, SSH, инструменты разработки, диагностики и отладки оборудования.", "linux"),
)


def run(*command):
    subprocess.run([str(item) for item in command], check=True)


def prepare(installer, minimal, developer, kernel, dtb, inputs, destination, board=BOARD, *, legacy=False):
    data_dir = Path(__file__).with_name("data")
    profile = BoardProfile.load(data_dir / (BOARD + ".json"))
    v12 = board == SUPPORTED_BOARDS[0]
    if v12:
        v12_profile = BoardProfile.load(data_dir / (board + ".json"))
        profile = v12_profile if legacy else v12_factory_profile(v12_profile, profile)
    inputs, destination = Path(inputs), Path(destination)
    sd_boot = inputs / "BOOT.BIN"
    if sha256_file(sd_boot) != (V12_SD_BOOT_SHA256 if v12 else SD_BOOT_SHA256):
        raise ValueError(f"BOOT.BIN differs from the tested SD boot chain for {board}")
    boot, images = destination / "boot", destination / "data/images"
    boot.mkdir(parents=True)
    images.mkdir(parents=True)
    shutil.copyfile(sd_boot, boot / "BOOT.BIN")
    with tempfile.TemporaryDirectory(dir=destination) as temporary:
        scratch = Path(temporary)
        sdr_input = inputs / ("stage17-sdr-v12-bench.pkg" if v12 else "stage17-sdr-attenuator-v13.pkg")
        if legacy:
            sdr_input = inputs / "stage17-sdr-v12-legacy.pkg"
        sdr = firmware.unpack(sdr_input, scratch / "sdr")
        verify = firmware.verify(sdr, profile)
        check_images(profile, sdr, verify)
        provenance = verify["provenance"]
        if (verify["variant"] != "sdr" or provenance.get("rf_working_commit") != "2ce53a6"
                or provenance.get("attenuator_commit") != "fa42d91"):
            raise ValueError("SD catalog requires Stage 17 RF with the v0911 attenuator update")
        reference = sdr / "boot-image.bin"
        boot_reference = {"size": reference.stat().st_size, "sha256": sha256_file(reference)}

        # The builder normally gets the pinned kernel assets from the workspace.
        # Use the supplied CI outputs in a private staging workspace here.
        original_root = builder.ROOT
        builder.ROOT = scratch
        try:
            if legacy:
                script = sdr / "boot.scr"
                if sha256_file(script) != LEGACY_V12_SCRIPT_SHA256:
                    raise ValueError("V1.2 UBIFS package requires the qualified NAND boot script")
                script_target = scratch / profile.nand["installation"]["slots"]["boot-script"]["artifact_source"]
                script_target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(script, script_target)
            for source, name in ((kernel, "kernel_cache"), (dtb, "dtb_cache")):
                target = scratch / profile.data["builder"][name]
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(source, target)
                if v12 and name == "dtb_cache":
                    nodes = subprocess.check_output(["fdtget", "-l", target, "/"], text=True).splitlines()
                    memory = next(node for node in nodes if node == "memory" or node.startswith("memory@"))
                    run("fdtput", "-t", "x", target, "/" + memory, "reg", "0", "40000000")
                    if legacy:
                        apply_profile_partitions(profile, target, rename={"rootfs-ubi": "ubi"},
                                                 remove=("bbt-tail",))
            overlay = "buildroot/external/board/zynqflash/overlay"
            shutil.copytree(original_root / overlay, scratch / overlay)
            packages = {"sdr": sdr_input}
            for kind, tree in (("minimal", minimal), ("developer", developer)):
                packages[kind] = builder.build(profile, "linux", scratch / kind,
                                               prebuilt=tree, boot_reference=reference)
        finally:
            builder.ROOT = original_root
        rows = []
        for key, name, description, variant in OPTIONS:
            target = images / (key + ".pkg")
            shutil.copyfile(packages[key], target)
            rows.append({"id": key, "name": name, "description": description, "variant": variant,
                         "file": target.name, "sha256": sha256_file(target), "size": target.stat().st_size})
        catalog = {"format": "zynqflash-sd-catalog-v1", "board": board,
                   "boot_reference": boot_reference, "images": rows}
        (images / "catalog.json").write_text(json.dumps(catalog, indent=2, sort_keys=True) + "\n")
        load_catalog(images, board)

        tree = scratch / "ram"
        shutil.copytree(Path(installer) / "target", tree, symlinks=True)
        source = Path(__file__).resolve().parent
        app = tree / "usr/lib/zynqflash-installer/zynqflash"
        shutil.copytree(source, app, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        assets = original_root / "buildroot/external/board/zynqflash/sd-installer"
        if not (tree / "usr/bin/zynqflash-local-ssh").is_file() or not (tree / "usr/sbin/dropbear").is_file():
            raise ValueError("Rebuild the installer userspace with subnet-scoped Dropbear")
        for name, output in (("prepare", "etc/init.d/S20installer"),
                             ("web", "etc/init.d/S90installer-web"), ("console", "usr/bin/zynqflash-console"),
                             ("ssh-inetd", "etc/init.d/S50dropbear"),
                             ("ssh-state", "usr/bin/zynqflash-installer-ssh-state"),
                             ("ssh-password", "usr/bin/zynqflash-ssh-password")):
            shutil.copyfile(assets / name, tree / output)
            (tree / output).chmod(0o755)
        key_helper = Path("usr/bin/zynqflash-ssh-key")
        shutil.copyfile(assets.parent / "overlay" / key_helper, tree / key_helper)
        (tree / key_helper).chmod(0o755)
        inittab = tree / "etc/inittab"
        text = inittab.read_text()
        text, replacements = re.subn(r"(?m)^ttyPS0::respawn:.*$", "ttyPS0::respawn:/usr/bin/zynqflash-console", text)
        if replacements != 1:
            raise ValueError("Expected one Buildroot UART getty entry")
        inittab.write_text(text)
        shadow = tree / "etc/shadow"
        shadow.write_text(re.sub(r"(?m)^root::", "root:*:", shadow.read_text()))
        (tree / "etc/network/interfaces").write_text("auto lo\niface lo inet loopback\nauto eth0\niface eth0 inet dhcp\n")
        (tree / "etc/hostname").write_text("zynqflash-installer\n")
        if (tree / "usr/sbin/avahi-daemon").is_file():
            # Buildroot adds package users in fakeroot. This initramfs is
            # packed from target/ before that filesystem-specific step.
            passwd, group = tree / "etc/passwd", tree / "etc/group"
            for path, entry in ((passwd, "avahi:x:450:450:Avahi:/run/avahi-daemon:/bin/false"),
                                (group, "avahi:x:450:")):
                lines = path.read_text().splitlines()
                if not any(line.startswith("avahi:") for line in lines):
                    if any(line.split(":")[2] == "450" for line in lines if ":" in line):
                        raise ValueError(f"Avahi account ID already allocated in {path.name}")
                    path.write_text("\n".join([*lines, entry]) + "\n")
        ramdisk = scratch / "installer.cpio.gz"
        create(tree, ramdisk, {"init": ("file", 0o755, (assets / "init").read_bytes())})
        installer_dtb = scratch / "installer.dtb"
        shutil.copyfile(scratch / profile.data["builder"]["dtb_cache"], installer_dtb)
        apply_profile_partitions(profile, installer_dtb)
        # The V1.3 design declares no SD write-protect pin (xlnx,has-wp=0).
        # The installer needs writable scratch and backup storage on its SD.
        run("fdtput", installer_dtb, "/axi/mmc@e0100000", "disable-wp")
        run("fdtput", "-t", "s", installer_dtb, "/chosen", "bootargs",
            "console=ttyPS0,115200 root=/dev/ram0 rdinit=/init")
        its = scratch / "installer.its"
        def image(name, path, kind, attributes=""):
            return (f'{name} {{ data=/incbin/("{Path(path).resolve()}"); type="{kind}"; arch="arm"; '
                    f'compression="none"; {attributes} hash {{ algo="sha256"; }}; }};')
        its.write_text('/dts-v1/; / { description="ZynqFlash Installer"; #address-cells=<1>; images {'
                       + image("kernel", kernel, "kernel", 'os="linux"; load=<0x00200000>; entry=<0x00200000>;')
                       + image("fdt", installer_dtb, "flat_dt")
                       + image("ramdisk", ramdisk, "ramdisk", 'os="linux";')
                       + '}; configurations { default="installer"; installer { kernel="kernel"; '
                         'fdt="fdt"; ramdisk="ramdisk"; }; }; };\n')
        fit = scratch / "installer.itb"
        run("mkimage", "-f", its, fit)
        (boot / "installer.itb").write_bytes(compatible_fit(fit.read_bytes()))
        command = scratch / "boot.cmd"
        command.write_text("if fatload mmc 0:1 0x08000000 installer.itb; then\n"
                           "  if iminfo 0x08000000; then bootm 0x08000000; fi\n"
                           "fi\necho ZynqFlash installer boot failed\n")
        run("mkimage", "-A", "arm", "-T", "script", "-C", "none", "-n", "ZynqFlash SD installer",
            "-d", command, boot / "boot.scr")
        run("dumpimage", "-l", boot / "installer.itb")


def prepare_universal(installer, minimal, developer, kernel, dtb, inputs, destination):
    """Assemble the common-FSBL candidate for hardware qualification."""
    destination.mkdir(parents=True)
    boot, images = destination / "boot", destination / "data/images"
    boot.mkdir()
    images.mkdir(parents=True)
    with tempfile.TemporaryDirectory(dir=destination) as temporary:
        for board in SUPPORTED_BOARDS:
            revision = board.rsplit("-", 1)[1].upper()
            stage = Path(temporary) / revision
            prepare(installer, minimal, developer, kernel, dtb, inputs / revision, stage, board)
            (stage / "data/images").rename(images / board)
            shutil.copyfile(stage / "boot/installer.itb", boot / f"installer-{revision}.itb")
            if revision == "V1.2":
                shutil.copyfile(stage / "boot/BOOT.BIN", boot / "BOOT.BIN")
                legacy_stage = Path(temporary) / "V1.2-UBIFS"
                prepare(installer, minimal, developer, kernel, dtb, inputs / revision,
                        legacy_stage, board, legacy=True)
                (legacy_stage / "data/images").rename(images / board / "legacy-ubifs")
                shutil.copyfile(legacy_stage / "boot/installer.itb", boot / "installer-V1.2-UBIFS.itb")
    command = destination / "universal.cmd"
    command.write_text("""\
setenv zf_installer
if dcache off && mw.l 0x04000004 0x19e7ad29 1 && mw.l 0x04000008 0x2d86e652 1 && mw.l 0x04000000 0x19e7ad29 1 && mw.l 0x24000000 0x2d86e652 1; then
  if cmp.l 0x24000000 0x04000008 1; then
    if cmp.l 0x04000000 0x04000004 1; then
      setenv zf_installer installer-V1.2.itb
      if nand read 0x04000000 0x9c0000 0x800; then
        if crc32 0x04000000 0x27f 0x04000800 && mw.l 0x04000804 0x8f4aa3a8 1 && cmp.l 0x04000800 0x04000804 1; then
          setenv zf_installer installer-V1.2-UBIFS.itb
        fi
      fi
    elif cmp.l 0x04000000 0x04000008 1; then
      setenv zf_installer installer-V1.3.itb
    fi
  fi
  if test -n "${zf_installer}"; then
    echo ZynqFlash DDR probe selected ${zf_installer}
    if fatload mmc 0:1 0x08000000 ${zf_installer}; then
      if iminfo 0x08000000; then bootm 0x08000000; fi
    fi
  fi
fi
echo ZynqFlash installer stopped: DDR or image validation failed
""")
    run("mkimage", "-A", "arm", "-T", "script", "-C", "none", "-n", "ZynqFlash dual-board candidate",
        "-d", command, boot / "boot.scr")
    command.unlink()


def main():
    command = argparse.ArgumentParser()
    for name in ("installer", "minimal", "developer", "kernel", "dtb", "inputs", "destination"):
        command.add_argument(name, type=Path)
    command.add_argument("--board", choices=(*SUPPORTED_BOARDS, "universal-bench"), default=BOARD)
    args = vars(command.parse_args())
    if args["board"] == "universal-bench":
        del args["board"]
        prepare_universal(**args)
    else:
        prepare(**args)


if __name__ == "__main__":
    main()
