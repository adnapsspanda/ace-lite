//! 后台任务：模型调用与工具执行在后台运行，不阻塞会话。

pub struct BackgroundTask {
    label: String,
    retries: u32,
}

impl BackgroundTask {
    pub fn retry(&mut self) -> bool {
        self.retries += 1;
        self.retries < 3
    }
}
