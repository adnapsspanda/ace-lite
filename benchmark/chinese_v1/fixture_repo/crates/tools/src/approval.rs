//! 工具审批：写文件、执行命令这类高风险调用需要显式审批。

/// 审批策略，决定哪些工具调用需要人工批准。
pub enum ApprovalPolicy {
    Allow,
    Ask,
    Deny,
}

/// 记录每一次审批决定，用于审计。
pub struct ApprovalLog {
    entries: Vec<String>,
}

impl ApprovalLog {
    pub fn record(&mut self, decision: &str) {
        self.entries.push(decision.to_string());
    }
}
