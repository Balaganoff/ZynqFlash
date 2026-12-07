# C2 browser FIR

This directory preserves the exact JavaScript verified on the receiver. The
content-addressed file is an optional browser extension for the nominal
12,000 samples/s C stream. It is loaded after the stock WebSDR audio script by
the HTML_HEAD setting. It falls back to stock audio preparation for other
input rates or when the input and output rates match. The existing A2
Buildroot patches remain the source for the external 54 MHz setup.

Run the offline regression test from the repository root with
`node tests/test_websdr_c2.js`. It checks the asset hash, stock fallback,
history resets, response, frame counts, packet partition independence and
I/Q isolation. The test uses synthetic samples.

The audio preparation routine is adapted from the WebSDR audio script in
OpenZynqSDRApp, which carries the following notices. The verified asset is
preserved byte for byte and this notice accompanies it.

- OpenWebRX (c) Copyright 2013–2014 Andras Retzler <randras@sdr.hu>.
- Copyright (c) 2015–2023 John Seamons, ZL4VO/KF6VO.

The adapted code is distributed under the GNU General Public License,
version 3 or any later version, without warranty. See the [GNU GPL](https://www.gnu.org/licenses/gpl-3.0.html)
and the [upstream source](https://github.com/iliasam/OpenZynqSDRApp).
