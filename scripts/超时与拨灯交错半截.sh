#!/usr/bin/env bash
# 超时与拨灯交错半截：超时判定与人工拨熄并发，半截须回到超时判定前水位；人工拨熄与超时自动熄核读行可区分。
source "$(dirname "${BASH_SOURCE[0]}")/lib.sh"

say "== 超时与拨灯交错半截 =="
set_hb 1 自动熄
D=$(mk_online_device 交错-拨熄 NB-IC01)
req POST /心跳/打点 "{\"device_id\":$D,\"ago_sec\":5}" >/dev/null

# 水位（超时判定前）
WL=$(view $D .lamp); WJ=$(view $D .join_state)
assert_eq "$WL" "亮" "判定前水位灯亮"
assert_eq "$WJ" "已入网" "判定前水位入网"

# 判定中途插入人工拨熄 → 并发冲突 → 回水位
OUT=$(req POST /心跳/超时判定 "{\"device_id\":$D,\"inject_interleave\":\"人工拨熄\"}")
assert_eq "$(echo "$OUT" | J .outcome)" "回滚·并发冲突" "并发半截须回滚"
assert_eq "$(view $D .lamp)" "$WL" "回滚后灯回水位"
assert_eq "$(view $D .join_state)" "$WJ" "回滚后入网态回水位"
assert_eq "$(view $D .still_normal_online)" "false" "回滚后仍不当正常在线"

# 心跳行：回滚行与人工拨熄行字段可区分
ROLL=$(req GET /核读廊/心跳行 | jq -c ".[]|select(.device_id==$D)|select(.outcome==\"回滚·并发冲突\")")
assert_eq "$(echo "$ROLL" | J .conflict)" "人工拨熄" "回滚行标冲突来源"
assert_has "$(req GET /核读廊 | jq -r '.[]|select(.kind=="在线灯")|.projection')" "人工拨熄" "人工拨熄在核读廊为人工拨灯"
assert_has "$(req GET /核读廊 | jq -r '.[]|select(.kind=="心跳")|.projection')" "心跳回退" "超时回滚在核读廊为心跳回退（不与人工拨灯混）"

summary
