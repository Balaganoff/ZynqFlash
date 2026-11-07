# Stage 11.2 — eRadioSDR software validation

Date: 2026-11-07. Target `root@192.168.1.53`, NAND Buildroot, SD physically absent. The installed application remains the original integrated eRadioSDR/OpenZynqSDR server and frontend; `WEBSDR_TEST_SOURCE=1` is enabled by the supervisor. Test IQ/waterfall are synthetic and labeled; hardware output paths are suppressed.

## Admin page diagnosis and fix

`/admin` is the original KiwiSDR-derived admin interface, served as `200 text/html`. `/admin/` is not a valid alias (404), because this page uses relative resource paths from `/admin`. After a cold start the page had shown the original “Database update in progress”/local interface pending state. The admin WebSocket could not authenticate until the backend had populated its local IPv4/netmask data.

Code inspection traced this to test mode deliberately skipping the normal `pvt_NET()` setup, which normally calls `find_local_IPs()`. The test-mode path now calls the local interface discovery routine without invoking DNS, curl, NAT, or other network maintenance actions. The runtime log confirms `NET(0): private IPv4 ... eth0` and `local interface discovery ready for local admin authentication` when the app is restarted after DHCP is up. Local admin auth then succeeds under the original policy (`admin_password` is blank and the remote address is on the local subnet); no auth bypass was added.

There was a boot race: WebSDR could start before DHCP, leaving local-admin state unavailable until service restart. `S98websdr` now waits up to 30 seconds for `eth0` IPv4 before starting the app. If DHCP does not arrive, it logs the timeout and starts anyway, preserving the normal receiver service. `sh -n` passed. The deployed init script SHA256 is `cee85813c4e78527e64ecdd7fcfa47286b1248d14e575691d45dbbc9be3205d0`; the previous target script was backed up locally as `backups/stage112-S98websdr-before-dhcp-wait` and on target as `/etc/init.d/S98websdr.before-dhcp-wait` (SHA256 `ccafa51c395702002660ea9ef49e08bcfbedab69e4e215c48f0990dc089cc5b9`). The app binary remains SHA256 `1647046065de8c58f8cbe5f9e8808ae9195a50db292905d66156078bdefaa0bc`.

Post-reboot validation confirmed the new init log `eth0 IPv4 ready; starting WebSDR` at 17 seconds uptime, supervisor and app processes running, and `/` plus `/admin` responding `200 text/html`. An offline asset fetch after reboot fetched all 37 script resources referenced by the admin HTML with status 200 and no failures; evidence is `logs/stage112-admin-assets-post-reboot.json`. The cold-boot browser DOM/WebSocket check was not rerun in this continuation because Selenium is not installed in the current host Python environment. Earlier Stage 11.2 Firefox checks did render the full original admin interface, open the `admin` WebSocket, and save/restore an original admin setting. Thus the race fix is verified at service startup and HTTP/resource level after reboot, while a repeat browser interaction immediately after reboot remains an explicit verification gap.

## Receiver controls and clients (browser tests performed earlier in Stage 11.2)

Original frontend tests confirmed frequency change (`5000.000` to `5001.000`, internal value 5,001,000 Hz), LSB→USB mode change, passband update and restore, waterfall floor save/reload/restore, volume save/reload/restore, and bookmark creation visible after reload. The admin “Log connections from local IP addresses?” setting was toggled off and back on through the original admin UI; its final value was restored and persisted in `/etc/websdr/admin.json` (SHA256 `f361649009782edf704f03d21ba47eb408796f34807c2dfdd560874e7606ad30`). User bookmarks and normal receiver preferences live in browser-side state/cookies in this frontend; they are not server-side board configuration.

Two simultaneous browser clients each maintained the original SND/WF WebSockets in OPEN/up state. Closing one left the other connected; reloading it reconnected successfully. A five-minute two-client stream run completed 20 status intervals without disconnects or supervisor restarts. App VmRSS ranged 31,112–31,920 KiB, VmHWM 31,920 KiB; system MemAvailable stayed around 961–962 MiB. Manual supervisor restart changed its PID and restored HTTP 200. These establish software-path resilience over the tested interval, not indefinite leak-free operation.

## Extensions and ADC boundary

The original extension menu lists FSK and NAVTEX, and their original UIs open with the extension WebSocket. Decoding test data is unavailable because the upstream package/source set contains no `FSK.test.12k.au` or `NAVTEX.test.12k.au`; no fake samples were substituted. Treat these as UI/transport-ready but sample/real-input dependent. Other packaged extension sample paths were present, but were not all fully decoder-validated. No actual ADC, RF reception, audio fidelity, true RF-derived waterfall, or TX path is claimed.

The project profile files (`sdr`, `analyzer`, `transceiver`, `home`, `diagnostic`) remain drafts with activation disabled; they are not yet integrated into an operational profile manager. Built-in receiver presets/bookmarks are a separate working frontend feature.

## Physical reboot and current resource state

After installing the updated init script, a board reboot completed without SD. SSH returned; `/dev/mmcblk0` is absent; root is `ubi0:rootfs`. The board reports Linux `5.15.36-xilinx-v2022.2-dirty`, two CPUs, `MemTotal=1026248 kB`, and `MemAvailable=966840 kB` in the current snapshot. UBIFS reports 151.1 MiB available. `admin.json` and `websdr.json` hashes remain the known values above. No NAND raw/MTD programming, U-Boot/environment change, SD use, or FPGA reconfiguration was performed during Stage 11.2.

Current snapshot: `logs/stage112-postboot-snapshot.txt`. `reports/STAGE11_WEBSDR.md` and `reports/STAGE11_DEPLOYMENT.md` contain earlier Stage 11 history; where their older “not yet tested” statements conflict, this Stage 11.2 report and Stage 11.2 evidence files are current.

## Completion status

Ready in software-only mode: original main UI and admin assets, HTTP server, synthetic-mode transport, basic tuning/mode/filter/volume/display/bookmark behavior, local admin authentication and settings persistence, simultaneous clients/reconnect, tested restart, and autostart after reboot without SD.

Remaining before calling every criterion fully closed: repeat the admin DOM/WebSocket interaction in a real browser immediately after a cold reboot; obtain or deliberately omit genuine FSK/NAVTEX sample assets; implement/activate the five role profiles if they are required as selectable board profiles. Hardware-dependent ADC/RF/audio/TX functions remain future work by design.
