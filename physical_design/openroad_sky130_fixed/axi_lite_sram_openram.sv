// ============================================================================
// SecVeriRL — AXI-Lite SRAM
// ============================================================================
// Simple synchronous SRAM with AXI-Lite slave interface.
// Parameterized depth and width.
// ============================================================================

module axi_lite_sram
  import secverirl_pkg::*;
#(
  parameter int ADDR_W    = 32,
  parameter int DATA_W    = 32,
  parameter int MEM_DEPTH = 16384,  // 64KB / 4 = 16K words
  parameter int MEM_AW    = $clog2(MEM_DEPTH)
)(
  input  logic              clk,
  input  logic              rst_n,

  // AXI-Lite Slave Interface
  // Write address
  input  logic              awvalid,
  output logic              awready,
  input  logic [ADDR_W-1:0] awaddr,

  // Write data
  input  logic              wvalid,
  output logic              wready,
  input  logic [DATA_W-1:0] wdata,
  input  logic [3:0]        wstrb,

  // Write response
  output logic              bvalid,
  input  logic              bready,
  output logic [1:0]        bresp,

  // Read address
  input  logic              arvalid,
  output logic              arready,
  input  logic [ADDR_W-1:0] araddr,

  // Read data
  output logic              rvalid,
  input  logic              rready,
  output logic [DATA_W-1:0] rdata,  // from the selected macro
  output logic [1:0]        rresp
);

  // Memory array
  // ---- physical implementation: 4 x sky130_sram_2kbyte_1rw1r_32x512_8 (8 KiB) ----
  logic [3:0]  bank_csb0, bank_csb1;
  logic [31:0] bank_dout [4];
  logic        wr_fire;
  logic [10:0] rd_word, wr_word;
  logic [1:0]  rd_bank_q;
  assign rd_word = araddr[12:2];
  genvar gb;
  for (gb = 0; gb < 4; gb++) begin : g_bank
    sky130_sram_2kbyte_1rw1r_32x512_8 u_sram (
      .clk0(clk), .csb0(bank_csb0[gb]), .web0(1'b0), .wmask0(wstrb), .addr0(wr_word[8:0]), .din0(wdata), .dout0(),
      .clk1(clk), .csb1(bank_csb1[gb]), .addr1(rd_word[8:0]), .dout1(bank_dout[gb]));
  end

  // State machines
  typedef enum logic [1:0] {
    WR_IDLE, WR_DATA, WR_RESP
  } wr_state_e;

  typedef enum logic [1:0] {
    RD_IDLE, RD_DATA
  } rd_state_e;

  wr_state_e wr_state;
  rd_state_e rd_state;

  logic [ADDR_W-1:0] wr_addr_reg;
  logic [ADDR_W-1:0] rd_addr_reg;

  logic [MEM_AW-1:0] wr_word_addr;
  assign wr_word_addr = wr_addr_reg[MEM_AW+1:2];
  assign wr_word  = wr_addr_reg[12:2];
  assign wr_fire  = (wr_state == WR_DATA) && wvalid && wready;
  always_comb for (int b = 0; b < 4; b++) begin
    bank_csb0[b] = !(wr_fire && wr_word[10:9] == b[1:0]);
    bank_csb1[b] = !(rd_state == RD_IDLE && arvalid && arready && rd_word[10:9] == b[1:0]);
  end
  assign rdata = bank_dout[rd_bank_q];

  // -----------------------------------------------------------------------
  // Write channel
  // -----------------------------------------------------------------------
  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      wr_state   <= WR_IDLE;
      awready    <= 1'b0;
      wready     <= 1'b0;
      bvalid     <= 1'b0;
      bresp      <= AXI_RESP_OKAY;
      wr_addr_reg <= '0;
    end else begin
      case (wr_state)
        WR_IDLE: begin
          bvalid  <= 1'b0;
          awready <= 1'b1;
          wready  <= 1'b0;
          if (awvalid && awready) begin
            wr_addr_reg <= awaddr;
            awready     <= 1'b0;
            wready      <= 1'b1;
            wr_state    <= WR_DATA;
          end
        end

        WR_DATA: begin
          if (wvalid && wready) begin
            // Byte-lane writes

            wready   <= 1'b0;
            bvalid   <= 1'b1;
            bresp    <= AXI_RESP_OKAY;
            wr_state <= WR_RESP;
          end
        end

        WR_RESP: begin
          if (bready) begin
            bvalid   <= 1'b0;
            wr_state <= WR_IDLE;
          end
        end

        default: wr_state <= WR_IDLE;
      endcase
    end
  end

  // -----------------------------------------------------------------------
  // Read channel
  // -----------------------------------------------------------------------
  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      rd_state   <= RD_IDLE;
      arready    <= 1'b0;
      rvalid     <= 1'b0;
      rd_bank_q  <= '0;
      rresp      <= AXI_RESP_OKAY;
      rd_addr_reg <= '0;
    end else begin
      case (rd_state)
        RD_IDLE: begin
          arready <= 1'b1;
          rvalid  <= 1'b0;
          if (arvalid && arready) begin
            rd_addr_reg <= araddr;
            arready     <= 1'b0;
            rvalid      <= 1'b1;
            rd_bank_q   <= rd_word[10:9];
            rresp       <= AXI_RESP_OKAY;
            rd_state    <= RD_DATA;
          end
        end

        RD_DATA: begin
          if (rready) begin
            rvalid   <= 1'b0;
            rd_state <= RD_IDLE;
          end
        end

        default: rd_state <= RD_IDLE;
      endcase
    end
  end

  // Initialize memory to zero (for simulation)

endmodule
