"""调度器：任务失败后按退避策略重试。

退避间隔逐次翻倍，超过上限后放弃。
"""


def schedule_retry(attempt: int, base_ms: int = 100) -> int:
    """计算第 attempt 次重试的退避间隔（毫秒）。"""
    return base_ms * (2 ** attempt)


def should_give_up(attempt: int, max_attempts: int = 5) -> bool:
    """是否应放弃继续重试。"""
    return attempt >= max_attempts
