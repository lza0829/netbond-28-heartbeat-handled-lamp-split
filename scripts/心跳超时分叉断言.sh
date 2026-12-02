#!/usr/bin/env bash
# 心跳超时分叉断言：同一「已入网亮灯后心跳超时」场景，两臂对「超时后灯亮灭」「是否仍当正常在线」相反可核。
source "$(dirname "${BASH_SOURCE[0]}")/lib.sh"

say "== 心跳超时分叉断言 =="

# —— 臂一：自动熄 ——
set_hb 1 自动熄
A=$(mk_online_device 分叉-自动 NB-FA01)
req POST /心跳/打点 "{\"device_id\":$A,\"ago_sec\":5}" >/dev/null   # 调短心跳制造超时
say "臂一·自动熄（设备$A）"
assert_eq "$(view $A .timed_out)" "true" "已判到超时"
assert_eq "$(view $A .lamp)" "亮" "超时前灯亮"
req POST /心跳/超时判定 "{\"device_id\":$A}" >/dev/null
assert_eq "$(view $A .lamp)" "熄" "自动熄后灯熄"
assert_eq "$(view $A .join_state)" "离线" "自动熄后入网态离线"
assert_eq "$(view $A .verdict)" "超时已离线" "自动熄判读"
assert_eq "$(view $A .still_normal_online)" "false" "自动熄后不得仍呈在线"
assert_eq "$(view $A .cred_status)" "有效" "自动熄后凭证仍有效可核"

# —— 臂二：待确认 ——
set_hb 1 待确认
B=$(mk_online_device 分叉-待确认 NB-FB01)
req POST /心跳/打点 "{\"device_id\":$B,\"ago_sec\":5}" >/dev/null
say "臂二·待确认（设备$B）"
req POST /心跳/超时判定 "{\"device_id\":$B}" >/dev/null
assert_eq "$(view $B .lamp)" "亮" "待确认后灯保持亮"
assert_eq "$(view $B .join_state)" "已入网" "待确认后入网态保持"
assert_eq "$(view $B .verdict)" "超时未确认" "待确认须标超时未确认"
assert_eq "$(view $B .still_normal_online)" "false" "待确认不得仍当正常在线"

# —— 两臂相反可核（同屏心跳行） ——
say "两臂对拍（核读廊心跳行）"
ROWA=$(req GET /核读廊/心跳行 | jq -c ".[]|select(.device_id==$A)|select(.outcome==\"已判定\")")
ROWB=$(req GET /核读廊/心跳行 | jq -c ".[]|select(.device_id==$B)|select(.outcome==\"已判定\")")
assert_eq "$(echo "$ROWA" | J .灯仍亮)" "false" "自动熄灯仍亮=否"
assert_eq "$(echo "$ROWB" | J .灯仍亮)" "true"  "待确认灯仍亮=是"
assert_eq "$(echo "$ROWA" | J .仍入网)" "false" "自动熄仍入网=否"
assert_eq "$(echo "$ROWB" | J .仍入网)" "true"  "待确认仍入网=是"
assert_eq "$(echo "$ROWA" | J .仍当正常在线)" "false" "自动熄仍当正常在线=否"
assert_eq "$(echo "$ROWB" | J .仍当正常在线)" "false" "待确认仍当正常在线=否"
assert_ne "$(echo "$ROWA" | J .灯仍亮)" "$(echo "$ROWB" | J .灯仍亮)" "两臂灯亮灭相反"
assert_ne "$(echo "$ROWA" | J .仍入网)" "$(echo "$ROWB" | J .仍入网)" "两臂入网态相反"

summary
