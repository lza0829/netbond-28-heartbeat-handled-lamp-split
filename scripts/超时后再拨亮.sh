#!/usr/bin/env bash
# 超时后再拨亮：自动熄后连拨亮不得绕过心跳规则/确认口径；须心跳恢复或人工确认后才可拨亮。
source "$(dirname "${BASH_SOURCE[0]}")/lib.sh"

say "== 超时后再拨亮 =="
set_hb 1 自动熄
D=$(mk_online_device 拨亮-自动 NB-RL01)
req POST /心跳/打点 "{\"device_id\":$D,\"ago_sec\":5}" >/dev/null
req POST /心跳/超时判定 "{\"device_id\":$D}" >/dev/null
assert_eq "$(view $D .lamp)" "熄" "自动熄后灯熄"
assert_eq "$(view $D .verdict)" "超时已离线" "判读超时已离线"

# 连拨亮三次：都应被拒，灯仍熄，不绕过确认口径
for i in 1 2 3; do
  R=$(req POST /在线灯/拨灯 "{\"device_id\":$D,\"lamp\":\"亮\"}")
  assert_has "$R" "心跳超时未了" "第${i}次拨亮被拒"
done
assert_eq "$(view $D .lamp)" "熄" "连拨亮后灯仍熄"
assert_eq "$(view $D .still_normal_online)" "false" "连拨亮后仍不呈在线"

# 绕过不得：直接拨亮不能改判读；须先人工确认
req POST /心跳/人工确认 "{\"device_id\":$D}" >/dev/null
assert_eq "$(view $D .verdict)" "超时已确认" "人工确认后判读"
R=$(req POST /在线灯/拨灯 "{\"device_id\":$D,\"lamp\":\"亮\"}")
assert_eq "$(echo "$R" | J .lamp)" "亮" "确认后拨亮放行"

summary
