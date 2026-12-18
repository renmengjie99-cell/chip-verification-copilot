from pydantic import BaseModel, Field


class LogEvent(BaseModel):
    timestamp: str | None = None
    severity: str
    component: str | None = None
    tag: str | None = None
    sim_time: int | None = None
    message: str
    raw: str


class RootCause(BaseModel):
    cause: str = Field(description="可能的根因，一句话")
    evidence: str = Field(description="日志中的证据")
    confidence: float = Field(description="0 到 1 的置信度")


class TriageReport(BaseModel):
    test_name: str = Field(description="失败的测试名")
    failure_type: str = Field(
        description="失败类型，如 burst_mismatch/data_mismatch/timeout/reset_race/compile_error/unknown"
    )
    root_causes: list[RootCause] = Field(description="按可能性从高到低排序的根因候选")
    suggested_fix: str = Field(description="建议的修复方向")
    missing_tests: list[str] = Field(description="建议补充的测试")
    needs_human_review: bool = Field(description="是否需要人工复核")
