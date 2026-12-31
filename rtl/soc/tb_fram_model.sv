`timescale 1ns/1ps
// Independent functional SPI slave for the supported FRAM command subset.
// Bytes survive reset of the host. This is not a vendor electrical model.
module tb_fram_model(input wire cs_n, sck, mosi, output wire miso);
    reg [7:0] mem [0:32767];
    reg [7:0] command=0, input_byte=0;
    reg [15:0] address=0;
    integer bits=0, reads=0, writes=0, enables=0, i;
    reg wel=0;
    initial for(i=0;i<32768;i=i+1) mem[i]=8'hff;
    assign miso = (!cs_n && command==8'h03 && bits>=24 && bits<32)
                  ? mem[address[14:0]][31-bits] : 1'b1;
    always @(negedge cs_n) begin bits=0; input_byte=0; address=0; command=0; end
    always @(posedge sck) if(!cs_n) begin
        input_byte={input_byte[6:0],mosi};
        bits=bits+1;
        case(bits)
            8: command=input_byte;
            16: address[15:8]=input_byte;
            24: address[7:0]=input_byte;
            32: if(command==8'h02) begin
                if(!wel || address[15]) $fatal(1,"bad FRAM WRITE");
                mem[address[14:0]]=input_byte; writes=writes+1;
            end
        endcase
        if(bits>32) $fatal(1,"unexpected SPI burst");
    end
    always @(posedge cs_n) begin
        if(command==8'h06 && bits==8) begin wel=1; enables=enables+1; end
        if(command==8'h02) wel=0;
        if(command==8'h03 && bits==32) begin
            if(address[15]) $fatal(1,"FRAM read address out of range");
            reads=reads+1;
        end
    end
endmodule
