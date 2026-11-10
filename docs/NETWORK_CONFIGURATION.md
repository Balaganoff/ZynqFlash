# ZynqFlash networking

New Linux and SDR images default to BusyBox `udhcpc` on `eth0` and hostname `zynqflash`. There is no NetworkManager or systemd dependency. The configuration lives at `/data/config/zynqflash/network.conf`, so replacing the rootfs preserves the selected mode when the existing `/data` volume is retained.

## Inspect and test

```sh
python3 zynqflash.py network show --target <current-ip-or-hostname>
python3 zynqflash.py network check --target <current-ip-or-hostname>
```

`check` also verifies the local WebSDR HTTP endpoint. A successful command itself confirms the SSH transport is available.

## Apply DHCP

```sh
python3 zynqflash.py network set --target <current-ip> --mode dhcp --hostname zynqflash --apply
```

## Apply static IPv4

```sh
python3 zynqflash.py network set --target <current-ip> --mode static \
  --address 192.168.1.58 --prefix 24 --gateway 192.168.1.1 \
  --dns 1.1.1.1,8.8.8.8 --hostname zynqflash --apply
```

Static settings must remain on the host's reachable subnet. Before apply, ZynqFlash checks that the configured by-id UART is an accessible character device. It snapshots the prior configuration and arms an on-board watchdog before restarting Ethernet. The CLI searches for the same MAC and pinned SSH host key on the new address, checks DHCP route/DNS/client state, and disarms rollback only after successful reconnection. If the process is interrupted, the target restores the snapshot when the watchdog expires or during the next boot. `network rollback --target <reachable-ip> --transaction <id> --apply` restores a still-pending transaction immediately.

UART is a recovery path if network discovery fails; it is not used to guess a new IP. SSH stays enabled. The interactive menu exposes the same DHCP/static flow.

`zynqflash.local` may work on networks with mDNS support, but DHCP itself does not depend on mDNS. Check the router lease table if the address is not known. The SDR mode is independent: network setup does not change `hardware` or explicit diagnostic `test` source selection.
