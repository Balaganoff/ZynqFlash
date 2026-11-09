# Build-time component choices

Run `zynqflash customize --menuconfig --output configs/my-linux.config`, then
`zynqflash build --config configs/my-linux.config --variant linux`.

Use Buildroot menuconfig for Python (`BR2_PACKAGE_PYTHON3`), MQTT
(`BR2_PACKAGE_MOSQUITTO`), I2C tools (`BR2_PACKAGE_I2C_TOOLS`), SPI tools,
GPIO/libgpiod and diagnostics. USB/Ethernet/UART controller support belongs in
the kernel configuration and revision-specific DT, not runtime package installs.
BusyBox, libc and base init are Buildroot configuration choices as well.
The default platform configs include SSH and NAND maintenance tools.
SDR selects BR2_PACKAGE_WEBSDR and its declared dependencies. No RF support
is implied by selecting this package; SOFTWARE TEST SOURCE stays enabled.
