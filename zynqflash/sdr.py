"""Read-only assessment of the original OpenZynqSDR hardware IQ path."""
from __future__ import annotations

import json


_PROBE = r'''#!/bin/sh
emit(){ printf '%s=%s\n' "$1" "$2"; }
read1(){ [ -r "$1" ] && { IFS= read -r v <"$1" || true; emit "$2" "$v"; } || emit "$2" unavailable; }
read1 /proc/sys/kernel/osrelease kernel
read1 /sys/class/fpga_manager/fpga0/name fpga_name
read1 /sys/class/fpga_manager/fpga0/state fpga_state
read1 /sys/class/fpga_manager/fpga0/status fpga_status
[ -d /proc/device-tree/openzynqsdr ] && emit dt_node present || emit dt_node absent
[ -e /sys/bus/platform/devices/openzynqsdr/driver ] && { emit platform_driver bound; read1 /sys/bus/platform/devices/openzynqsdr/driver/module/version driver_version; } || emit platform_driver unbound
[ -e /dev/sdrdma ] && emit sdrdma_device present || emit sdrdma_device absent
[ -e /dev/sdrdma-stream-ro ] && emit stream_ro_device present || emit stream_ro_device absent
[ -e /dev/spidev0.0 ] && emit spi_device present || emit spi_device absent
[ -e /usr/bin/websdr.bin ] && emit websdr_binary present || emit websdr_binary absent
clk=/sys/kernel/debug/clk/clk_summary
mounted_debugfs=0
if [ ! -r "$clk" ] && ! grep -q ' /sys/kernel/debug debugfs ' /proc/mounts; then
 mount -t debugfs debugfs /sys/kernel/debug 2>/dev/null && mounted_debugfs=1 || true
fi
if [ -r "$clk" ]; then
 clock_rates=$(awk '$1 ~ /^fclk[0-3]$/ {printf "%s=%sHz(en=%s,hw=%s);",$1,$5,$2,$9}' "$clk")
 emit clock_summary available
 emit pl_fclk_rates "${clock_rates:-not reported}"
else
 emit clock_summary unavailable
 emit pl_fclk_rates unavailable
fi
[ "$mounted_debugfs" -eq 0 ] || umount /sys/kernel/debug 2>/dev/null || true
iio_names=''
for d in /sys/bus/iio/devices/iio:device*; do
 [ -e "$d" ] || continue
 name=unknown; [ ! -r "$d/name" ] || { IFS= read -r name <"$d/name" || true; }
 iio_names="${iio_names}${iio_names:+,}${name}"
done
emit iio_devices "${iio_names:-none}"
[ -f /usr/share/zynqflash/websdr-test-source ] && emit test_source_compiled yes || emit test_source_compiled no
mode=hardware; [ -r /data/config/zynqflash/sdr-source ] && { IFS= read -r mode </data/config/zynqflash/sdr-source || true; }
emit configured_mode "$mode"
test_active=0
for p in $(pidof websdr.bin 2>/dev/null); do
 if [ -r /proc/$p/environ ] && tr '\000' '\n' </proc/$p/environ | grep -qx 'WEBSDR_TEST_SOURCE=1'; then test_active=1; fi
done
emit test_source_active "$test_active"
irq_lines=$(awk '($1 ~ /^([0-9]+):$/) && ($0 ~ /openzynqsdr|sdrdma/) {gsub(":","",$1); print $1 ":" $2}' /proc/interrupts 2>/dev/null | tr '\n' ',')
emit sdr_irqs "${irq_lines:-none}"
stats=/sys/class/misc/sdrdma/stats
if [ -r "$stats" ]; then
 read1 "$stats" sdrdma_sample_start
 sleep 2
 read1 "$stats" sdrdma_sample_end
fi
'''


def parse_probe(text: str) -> dict[str, str]:
    result = {}
    for line in text.splitlines():
        if '=' in line:
            key, value = line.split('=', 1)
            result[key] = value
    return result


def _driver_counters(line: str) -> dict[str, int]:
    counters = {}
    for item in line.split():
        key, _, value = item.partition('=')
        if value.isascii() and value.isdecimal():
            counters[key] = int(value)
    return counters


def assess(raw: dict[str, str]) -> dict:
    app = raw.get('websdr_binary') == 'present'
    fpga_operating = raw.get('fpga_state') == 'operating'
    driver = raw.get('platform_driver') == 'bound' and raw.get('sdrdma_device') == 'present'
    test = raw.get('test_source_active') == '1'
    irq = raw.get('sdr_irqs', 'none')
    start = _driver_counters(raw.get('sdrdma_sample_start', ''))
    end = _driver_counters(raw.get('sdrdma_sample_end', ''))
    stats = end or _driver_counters(raw.get('sdrdma_stats', ''))
    deltas = {
        key: end[key] - start[key]
        if key in start and key in end and end[key] >= start[key] else None
        for key in ('rx_frames', 'wf0_frames', 'wf1_frames', 'rx_irq', 'wf0_irq', 'wf1_irq',
                    'rx_drops', 'rx_unstable')
    }
    frame_deltas = {key: deltas[key] for key in ('rx_frames', 'wf0_frames', 'wf1_frames')}
    irq_deltas = {key: deltas[key] for key in ('rx_irq', 'wf0_irq', 'wf1_irq')}
    irq_seen = any((value or 0) > 0 for value in irq_deltas.values())
    fresh_rx = (frame_deltas['rx_frames'] or 0) > 0
    frames = stats.get('rx_frames', 0)
    blockers = []
    if not app: blockers.append('WebSDR application is not installed')
    if test: blockers.append('WebSDR is currently using the explicitly marked synthetic test source')
    if not fpga_operating: blockers.append('FPGA Manager does not report an operating fabric')
    if raw.get('dt_node') != 'present': blockers.append('original openzynqsdr Device Tree node is absent')
    if not driver: blockers.append('original /dev/sdrdma driver/interface is not ready')
    if not (irq_deltas['rx_irq'] or 0): blockers.append('no new RX IRQ observed')
    if frame_deltas['rx_frames'] is None: blockers.append('RX frame counters unavailable or reset during observation')
    elif not fresh_rx: blockers.append('safe SDRDMA driver captured no new IQ frames during observation')
    return {
        'software': {'websdr_installed': app, 'configured_source': raw.get('configured_mode', 'unknown'), 'test_source_compiled': raw.get('test_source_compiled') == 'yes', 'test_source_active': test},
        'fpga': {'manager_state': raw.get('fpga_state', 'unknown'), 'manager_name': raw.get('fpga_name', 'unknown'), 'bitstream_identity': 'not exposed by this FPGA Manager interface'},
        'linux_iq_path': {'device_tree_node': raw.get('dt_node'), 'platform_driver': raw.get('platform_driver'), 'driver_version': raw.get('driver_version'), 'safe_sdrdma_device': raw.get('sdrdma_device'), 'diagnostic_stream_device': raw.get('stream_ro_device'), 'spi_device': raw.get('spi_device'), 'irq_counters': irq, 'driver_counters': stats, 'transfer_model': 'PL-owned reserved-DDR buffers; not Linux DMAengine', 'clock_summary': raw.get('clock_summary'), 'ps_to_pl_fclk_rates': raw.get('pl_fclk_rates', 'unknown'), 'iio_devices': raw.get('iio_devices', 'unknown')},
        'assessment': {'software_present': app, 'fpga_driver_path_structurally_ready': bool(fpga_operating and driver and raw.get('dt_node') == 'present'), 'irq_activity_observed': irq_seen, 'iq_frames_captured': frames, 'iq_transfer_confirmed': driver and not test and fresh_rx, 'rf_reception_confirmed': False, 'external_sdr_adc_confirmed': False, 'blockers': blockers},
        'live_capture': {'interval_seconds': 2, 'frame_deltas': frame_deltas, 'irq_deltas': irq_deltas, 'rx_drops': deltas['rx_drops'], 'rx_unstable': deltas['rx_unstable']},
    }


def diagnose(ssh, board_profile=None) -> dict:
    raw = parse_probe(ssh.run(_PROBE))
    result = assess(raw)
    result['board_profile'] = board_profile.board_id if board_profile else None
    result['physical_rf_reception_requires_known_signal_test'] = True
    return result
