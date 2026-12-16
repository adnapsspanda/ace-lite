//! SSE 传输层：从 HTTP 响应体读出字节流，聚合成领域事件。

/// 把响应体包成可取消的流，保留半行缓冲。
pub struct SseStream {
    line: Vec<u8>,
    pending: Vec<String>,
    done: bool,
    finished: bool,
}

impl SseStream {
    pub fn fill(&mut self, chunk: &[u8]) -> bool {
        self.line.extend_from_slice(chunk);
        self.line.ends_with(b"\n")
    }

    pub fn is_finished(&self) -> bool {
        self.finished
    }
}
