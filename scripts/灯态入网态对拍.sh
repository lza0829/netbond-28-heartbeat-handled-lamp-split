#!/usr/bin/env bash
# 灯态入网态对拍：超时后立刻读灯与入网态，再翻核读廊/凭证匣/回退痕/配网闸/握手轨联核，四面一致不混账。
source "$(dirname "${BASH_SOURCE[0]}")/lib.sh"

say "== 灯态入网态对拍 =="
set_hb 1 自动熄
D=$(mk_online_device 对拍-自动 NB-CP01)
req POST /心跳/打点 "{\"device_id\":$D,\"ago_sec\":5}" >/dev/null
req POST /心跳/超时判定 "{\"device_id\":$D}" >/dev/null

# 立刻读灯与入网态
L=$(req GET /在线灯 | jq -r ".[]|select(.device_id==$D)|.lamp")
J=$(req GET /待入网册 | jq -r ".[]|select(.id==$D)|.join_state")
assert_eq "$L" "熄" "在线灯投影=熄"
assert_eq "$J" "离线" "待入网册离线态=离线"

# 再翻核读廊心跳行：与灯/入网态一致
ROW=$(req GET /核读廊/心跳行 | jq -c ".[]|select(.device_id==$D)|select(.outcome==\"已判定\")")
assert_eq "$(echo "$ROW" | J .lamp_after)" "熄" "心跳行灯态与在线灯一致"
assert_eq "$(echo "$ROW" | J .join_after)" "离线" "心跳行入网态与待入网册一致"
assert_eq "$(echo "$ROW" | J .仍当正常在线)" "false" "心跳行不呈正常在线"

# 凭证匣旁读：自动熄后凭证仍有效
assert_eq "$(req GET /凭证匣 | jq -r ".[]|select(.device_id==$D)|.status")" "有效" "凭证匣旁读仍有效"

# 回退痕旁读：心跳超时不得在此记账（与回退后灯分账）
assert_eq "$(req GET /回退痕 | jq "[.[]|select(.session_id!=null)]|length")" "$(req GET /回退痕 | jq length)" "回退痕无心跳混账行"

# 配网闸/握手轨旁读：超时不动会话与握手
assert_eq "$(req GET /配网闸 | jq -r ".[]|select(.device_id==$D)|.status")" "已入网" "配网闸会话态不被超时改写"
assert_ne "$(req GET /握手轨 | jq "[.[]]|length")" "0" "握手轨步数仍在"

# 读侧「超时后灯与入网态听谁」可复核
assert_eq "$(view $D .online_claim)" "超时已离线" "读侧判读=超时已离线"

summary
