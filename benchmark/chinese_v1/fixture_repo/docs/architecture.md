# 架构设计

## 会话与状态机

会话（session）持有状态机（state machine），状态机用 TurnState 表达生命周期。
状态迁移由 `can_transition_to` 判定。

## 审批与权限

审批（approval）策略决定工具调用是否需要人工批准。

## 传输层

SSE 传输层（transport）把 HTTP 响应体读成事件流。

## 会话持久化

会话日志（jsonl store）以 JSONL 落盘，重启后重放（replay）。
