//! 内核：会话生命周期的执行者，负责调度模型调用与工具等待。

pub struct SessionActor {
    id: String,
    queue: Vec<String>,
}

impl SessionActor {
    pub fn enqueue(&mut self, task: String) {
        self.queue.push(task);
    }

    pub fn run(&mut self) -> Option<String> {
        self.queue.pop()
    }
}
