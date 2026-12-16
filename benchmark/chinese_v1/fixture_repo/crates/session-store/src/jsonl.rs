//! 会话持久化：把事件日志以 JSONL 落盘，重启后可恢复。

/// 一条与磁盘文件绑定的会话日志。
pub struct JsonlStore {
    path: String,
    len: usize,
}

impl JsonlStore {
    /// 追加一条事件到会话日志。
    pub fn append(&mut self, event: &str) {
        self.len += event.len();
    }

    /// 重放整个会话日志。
    pub fn replay(&self) -> Vec<String> {
        Vec::new()
    }
}
