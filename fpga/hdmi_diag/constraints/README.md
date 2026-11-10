# HDMI constraints: intentionally not qualified

The upstream HatBoard README describes 8 PL pins for HDMI TMDS but does not
publish the exact FPGA package-ball constraints in the text. The KiCad project
must be parsed and checked against the XC7Z010 package and the actual HatBoard
before an XDC can be generated. Do not synthesize/program this prototype for a
physical display. The source currently produces only a 640x480 pixel-domain
raster; it lacks TMDS encoding, OSERDES/clocking, board pin constraints and a
Linux framebuffer path.
