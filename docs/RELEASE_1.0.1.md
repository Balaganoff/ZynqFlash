# ZynqFlash Installer 1.0.1 — NAND boot-chain fix

## English

Corrected universal SD installer for Antminer S9 XC7Z010 boards with 512 MiB or 1 GiB DDR. Includes Linux + SDR and Linux + Developer, the bilingual web UI, UART menu, NAND backup, recovery and readback verification.

- Installation no longer stops solely because the existing NAND boot-chain SHA-256 differs from the known fingerprints. The existing FSBL/FPGA/U-Boot are preserved; an unknown chain is recorded in the transaction log.
- DDR, NAND model and geometry, ECC, partition layout, package integrity, backup and write/readback checks remain enabled.
- The user confirmed that this exact corrected image works. Installed firmware payloads are unchanged. An unknown bootloader's ability to boot the installed system must still be checked on the actual board.
- Download `ZynqFlash-Installer-1.0.1-universal.img.gz` and `SHA256SUMS`. Verify the archive hash, extract the `.img`, then write it to the SD. The payload is the tested Installer 1.0 image with the boot-chain fix.

**Root password and SSH:** no root password is set by default. UART root access opens without a password; SSH login with an empty password is not enabled. For password-based SSH access and security, set your own non-empty password:

1. In the **SD installer**, open UART menu **7 — Root maintenance shell** and run `zynqflash-ssh-password`. The password is saved on that SD; installer SSH is limited to the local subnet.
2. In the **installed NAND system**, SSH defaults to public-key authentication. To enable password authentication, run these commands from its UART console:

```sh
passwd
sed -i 's/^DROPBEAR_ARGS="-s"$/DROPBEAR_ARGS=""/' /etc/default/dropbear
/etc/init.d/S50dropbear restart
```

Enter your new non-empty password twice when prompted. The installer SD password is not automatically copied into NAND.

3. Connect with `ssh root@<board-IP>`. Alternatively, install your public key with `zynqflash-ssh-key`.

Keep physical UART access protected. There is no shared factory password.

## Русский

Исправленный универсальный SD-установщик для Antminer S9 XC7Z010 с 512 МиБ или 1 ГиБ DDR. Содержит Linux + SDR и Linux + Developer, двуязычный веб-интерфейс, UART-меню, резервное копирование, восстановление и обратную сверку NAND.

- Установка больше не останавливается только из-за несовпадения SHA-256 существующей загрузочной цепочки NAND с известными образцами. FSBL/FPGA/U-Boot сохраняются; неизвестная цепочка отмечается в журнале.
- Проверки DDR, модели и геометрии NAND, ECC, разметки, целостности пакетов, резервной копии и записанных данных сохранены.
- Пользователь подтвердил работу именно этого исправленного образа. Пакеты устанавливаемых систем не изменены. Загрузку установленной системы с неизвестным загрузчиком всё равно нужно проверить на конкретной плате.
- Скачайте `ZynqFlash-Installer-1.0.1-universal.img.gz` и `SHA256SUMS`. Проверьте контрольную сумму архива, распакуйте `.img` и запишите его на SD. Внутри — проверенный Installer 1.0 с исправлением проверки загрузочной цепочки.

**Пароль root и SSH:** по умолчанию пароль root не задан. UART-консоль root открывается без пароля; вход по SSH с пустым паролем не включён. Для доступа по SSH с паролем и безопасности задайте свой непустой пароль:

1. В **SD-установщике** выберите в UART пункт **7 — Root maintenance shell** и выполните `zynqflash-ssh-password`. Пароль сохраняется на этой SD; SSH установщика ограничен локальной подсетью.
2. В **установленной NAND-системе** SSH по умолчанию разрешает вход по ключу. Для включения входа по паролю выполните через её UART-консоль:

```sh
passwd
sed -i 's/^DROPBEAR_ARGS="-s"$/DROPBEAR_ARGS=""/' /etc/default/dropbear
/etc/init.d/S50dropbear restart
```

На запрос дважды введите новый непустой пароль. Пароль SD-установщика автоматически не переносится в NAND.

3. Подключайтесь командой `ssh root@<IP-платы>`. Альтернатива — установка открытого ключа через `zynqflash-ssh-key`.

Ограничьте физический доступ к UART. Общего заводского пароля нет.

Uncompressed image / распакованный образ SHA-256:

```text
3ec323b1fd008591f0b961733149ad0bf93592403ea85f3bc368f133178f1b26
```

[Upstream components and licenses / Первоисточники и лицензии](https://github.com/Balaganoff/ZynqFlash/blob/v1.0.1/docs/UPSTREAM.md) · [Technical notes / Технические детали](https://github.com/Balaganoff/ZynqFlash/blob/v1.0.1/docs/INSTALLER_1_0.md)
