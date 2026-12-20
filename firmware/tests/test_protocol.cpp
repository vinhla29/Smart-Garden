// test_protocol.cpp - kiem thu si_protocol.h tren PC (T06)
// g++ -std=c++17 -I../lib/si_protocol test_protocol.cpp -o t && ./t
#include <cstdio>
#include <cstddef>
#include "si_protocol.h"

static int fails = 0;
#define CHECK(c, m) do { if (!(c)) { printf("FAIL: %s\n", m); fails++; } else printf("ok  : %s\n", m); } while (0)

int main() {
    CHECK(sizeof(si_packet_t) == 32, "si_packet_t = 32 byte");
    CHECK(offsetof(si_packet_t, soil) == 4, "soil o offset 4");
    CHECK(offsetof(si_packet_t, dist_mm) == 20, "dist_mm o offset 20");
    CHECK(offsetof(si_packet_t, cmd) == 24, "cmd o offset 24");
    CHECK(offsetof(si_packet_t, fault) == 29, "fault o offset 29");
    CHECK(offsetof(si_packet_t, reserved) == 30, "reserved o offset 30");

    si_packet_t p;
    si_init(&p, PK_CMD, NODE_A, 7);
    CHECK(p.type == PK_CMD && p.node_id == NODE_A && p.seq == 7, "si_init dat type/node/seq");
    CHECK(isnan(p.soil) && isnan(p.dist_mm), "si_init: so do chua co = NAN");
    CHECK(p.cmd == C_NONE && p.pump_state == 0, "si_init: cmd = 0");
    CHECK(si_valid((uint8_t *)&p, sizeof(p)), "goi hop le");
    CHECK(!si_valid((uint8_t *)&p, 28), "sai do dai -> loai");
    p.type = 9;
    CHECK(!si_valid((uint8_t *)&p, sizeof(p)), "type la -> loai");
    p.type = PK_ACK; p.node_id = 5;
    CHECK(!si_valid((uint8_t *)&p, sizeof(p)), "node_id la -> loai");

    si_dedup_t d = {0, false};
    CHECK(!si_is_dup(&d, 10), "lenh seq 10 lan dau: thuc hien");
    CHECK(si_is_dup(&d, 10), "seq 10 gui lai: chi ACK");
    CHECK(!si_is_dup(&d, 11), "seq 11: thuc hien");
    CHECK(!si_is_dup(&d, 10), "seq 10 sau 11: thuc hien (khong phai gui lai)");

    CHECK(si_pump_check(5, true, true, 40000, 35000) == RS_OK, "bon con nuoc, so muc moi -> bom");
    CHECK(si_pump_check(5, false, true, 40000, 35000) == RS_TANK_EMPTY, "bon can -> tu choi");
    CHECK(si_pump_check(5, true, false, 40000, 0) == RS_NO_LEVEL, "chua co so muc -> tu choi");
    CHECK(si_pump_check(5, true, true, 70001, 40000) == RS_NO_LEVEL, "qua 30 s khong co so muc -> tu choi");
    CHECK(si_pump_check(0, true, true, 1, 1) == RS_BAD_ARG, "0 giay -> bad_arg");
    CHECK(si_clamp_sec(40) == 15 && si_clamp_sec(5) == 5, "gioi han 15 s moi lenh");

    // ma ket qua trung voi code Node B YoloUNO
    CHECK(RS_EMPTY == 1 && RS_STALE == 2 && RS_BUSY == 3 && RS_BADCMD == 4, "RS_* khop Node B");
    CHECK(SI_ACK == 3 && CMD_WATER == 1 && CMD_FAN_OFF == 4, "ten SI_/CMD_ khop Node B");
    CHECK(C_WATER_DS == 5 && CMD_WATER_DS == 5 && PUMP_MAX_S * 10 <= 255, "lenh bom theo 0,1 s vua 1 byte");
    CHECK(si_reason(RS_BUSY)[0] == 'b' && siReason(-1)[0] == 'n', "ly do busy / B khong tra loi");

    si_tank_t tk = {TANK_CONFIRM, false};
    CHECK(!tk.ok, "chua do lan nao -> chua cho bom");
    CHECK(si_tank_step(&tk, 120, 135, TANK_CONFIRM), "duoi nguong -> con nuoc");
    CHECK(si_tank_step(&tk, 137, 135, TANK_CONFIRM), "qua nguong 1 lan (song nuoc) -> van con");
    CHECK(si_tank_step(&tk, 130, 135, TANK_CONFIRM), "lai duoi nguong -> dem lai tu dau");
    si_tank_step(&tk, 137, 135, TANK_CONFIRM);
    CHECK(!si_tank_step(&tk, 136, 135, TANK_CONFIRM), "2 lan lien tiep qua nguong -> can");
    CHECK(!si_tank_step(&tk, NAN, 135, TANK_CONFIRM), "mat phan hoi sieu am -> can");
    CHECK(si_tank_step(&tk, 100, 135, 1) && !si_tank_step(&tk, 140, 135, 1), "do cham (trung vi 5 mau): 1 lan la du");
    CHECK(!si_tank_step(&tk, 134, 135, 1), "vua can: len lai 1 mm chua tinh co nuoc (tre 3 mm)");
    CHECK(si_tank_step(&tk, 131.5f, 135, 1), "len lai qua 3 mm -> co nuoc");

    printf("\n%s (%d loi)\n", fails ? "THAT BAI" : "TAT CA DAT", fails);
    return fails ? 1 : 0;
}
