module hdmi_timing_tb;
    logic pixel_clk = 0;
    logic reset_n = 0;
    logic hsync_n, vsync_n, active_video;
    logic [7:0] red, green, blue;
    hdmi_timing dut(.*);
    always #1 pixel_clk = ~pixel_clk;
    initial begin
        repeat (3) @(posedge pixel_clk);
        reset_n <= 1;
        repeat (800 * 525 + 3) @(posedge pixel_clk);
        if (dut.x >= 800 || dut.y >= 525) $fatal(1, "raster counters out of range");
        $display("PASS raster counter bounds");
        $finish;
    end
endmodule
