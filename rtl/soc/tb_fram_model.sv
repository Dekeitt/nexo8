`timescale 1ns/1ps
// Independent functional SPI slave for the supported FRAM command subset, with bursts
// that wrap from 7FFF to 0. Bytes survive reset of the host. It also checks the order of the
// edges that the data sheet asks for. This is not a vendor electrical model.
module tb_fram_model(input wire cs_n, sck, mosi, output wire miso);
    reg [7:0] mem [0:32767];
    reg [7:0] command=0, input_byte=0, output_byte=8'hff;
    reg [15:0] address=0;
    // Commands understood, and bytes written or sent whole.
    integer bits=0, reads=0, writes=0, enables=0, bytes_read=0, bytes_written=0, partial=0, i;
    reg wel=0;
    realtime fell=0, selected=0, released=0;
    initial for(i=0;i<32768;i=i+1) mem[i]=8'hff;
    assign miso = (!cs_n && command==8'h03 && bits>=24) ? output_byte[7-(bits%8)] : 1'b1;
    always @(negedge cs_n) begin
        if(sck!==0) $fatal(1,"FRAM selected with the clock high");
        if(released>0 && $realtime-released<20) $fatal(1,"FRAM deselected for too short");
        selected=$realtime;
        bits=0; input_byte=0; address=0; command=0;
    end
    always @(negedge sck) begin
        fell=$realtime;
        if(!cs_n && command==8'h03 && bits>=24 && bits%8==0) begin
            output_byte=mem[address[14:0]];
        end
    end
    always @(posedge sck) if(!cs_n) begin
        if($realtime-selected<10) $fatal(1,"FRAM clock too close to CS");
        input_byte={input_byte[6:0],mosi};
        bits=bits+1;
        if(bits==8) command=input_byte;
        if(bits==16) address[15:8]=input_byte;
        if(bits==24) begin
            address[7:0]=input_byte;
            if(address[15]) $fatal(1,"FRAM address out of range");
        end
        if(bits>=32 && bits%8==0) begin
            if(command==8'h02) begin
                if(!wel) $fatal(1,"bad FRAM WRITE");
                mem[address[14:0]]=input_byte; bytes_written=bytes_written+1;
            end
            if(command==8'h03) bytes_read=bytes_read+1;
            address[14:0]=address[14:0]+1;
        end
    end
    always @(posedge cs_n) begin
        released=$realtime;
        if(bits>0 && (sck!==0 || $realtime-fell<10)) $fatal(1,"FRAM released too close to the clock");
        if(command==8'h06 && bits==8) begin wel=1; enables=enables+1; end
        if(command==8'h02) begin
            wel=0; writes=writes+1;
            if(bits%8!=0 || bits<32) partial=partial+1;
        end
        if(command==8'h03 && bits>=32) reads=reads+1;
    end
endmodule
