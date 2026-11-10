// Simulation prototype only: 640x480 raster/timing and RGB test pattern.
// This is not an HDMI TMDS transmitter. The HatBoard PL pin constraints,
// serializers, clocking and electrical validation are intentionally absent.
module hdmi_timing (
    input  logic       pixel_clk,
    input  logic       reset_n,
    output logic       hsync_n,
    output logic       vsync_n,
    output logic       active_video,
    output logic [7:0] red,
    output logic [7:0] green,
    output logic [7:0] blue
);
    localparam int H_VISIBLE = 640;
    localparam int H_FRONT = 16;
    localparam int H_SYNC = 96;
    localparam int H_BACK = 48;
    localparam int H_TOTAL = H_VISIBLE + H_FRONT + H_SYNC + H_BACK;
    localparam int V_VISIBLE = 480;
    localparam int V_FRONT = 10;
    localparam int V_SYNC = 2;
    localparam int V_BACK = 33;
    localparam int V_TOTAL = V_VISIBLE + V_FRONT + V_SYNC + V_BACK;

    logic [$clog2(H_TOTAL)-1:0] x;
    logic [$clog2(V_TOTAL)-1:0] y;

    always_ff @(posedge pixel_clk or negedge reset_n) begin
        if (!reset_n) begin
            x <= '0;
            y <= '0;
        end else if (x == H_TOTAL - 1) begin
            x <= '0;
            y <= (y == V_TOTAL - 1) ? '0 : y + 1'b1;
        end else begin
            x <= x + 1'b1;
        end
    end

    always_comb begin
        active_video = (x < H_VISIBLE) && (y < V_VISIBLE);
        hsync_n = !((x >= H_VISIBLE + H_FRONT) && (x < H_VISIBLE + H_FRONT + H_SYNC));
        vsync_n = !((y >= V_VISIBLE + V_FRONT) && (y < V_VISIBLE + V_FRONT + V_SYNC));
        red = 8'h00;
        green = 8'h00;
        blue = 8'h00;
        if (active_video) begin
            if (x < 80)       red = 8'hff;
            else if (x < 160) green = 8'hff;
            else if (x < 240) blue = 8'hff;
            else if (x < 320) begin red = 8'hff; green = 8'hff; end
            else if (x < 400) begin green = 8'hff; blue = 8'hff; end
            else if (x < 480) begin red = 8'hff; blue = 8'hff; end
            else if (x < 560) begin red = 8'hff; green = 8'hff; blue = 8'hff; end
            else red = 8'h80;
        end
    end
endmodule
