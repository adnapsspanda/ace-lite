//! Turn 状态机：把架构方案的状态图变成可执行的合法性判定。
//!
//! 终态只能提交一次；从终态出发的迁移一律拒绝。

/// Turn 的生命周期状态。
pub enum TurnState {
    Accepted,
    Running,
    AwaitingApproval,
    Completed,
    Failed,
    Cancelled,
    Interrupted,
}

impl TurnState {
    /// 是否允许作为 Turn 的执行中状态（可被取消）。
    pub const fn is_active(self) -> bool {
        matches!(self, Self::Accepted | Self::Running | Self::AwaitingApproval)
    }

    /// 状态迁移是否合法：把状态图的每一条边逐条对齐。
    pub const fn can_transition_to(self, next: Self) -> bool {
        matches!(
            (self, next),
            (Self::Accepted, Self::Running)
                | (Self::Running, Self::Completed)
                | (Self::Running, Self::Failed)
                | (Self::Running, Self::Cancelled)
        )
    }
}
