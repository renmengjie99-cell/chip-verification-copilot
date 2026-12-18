"""LLM 根因分析：懒初始化模型 + 重试 1 次 + 失败兜底。"""
from __future__ import annotations

import re

from dotenv import load_dotenv
from langchain.chat_models import init_chat_model
from langchain_core.messages import HumanMessage, SystemMessage

from . import config
from .models import LogEvent, RootCause, TriageReport

load_dotenv(config.PROJECT_ROOT / ".env")

_structured_llm = None

_RUNNING_TEST_RE = re.compile(r"Running test\s+([A-Za-z0-9_]+)")


def get_structured_llm():
    """首次使用时才初始化模型；没有 Key / 导入模块时不会报错。"""
    global _structured_llm
    if _structured_llm is None:
        llm = init_chat_model(config.LLM_MODEL)
        _structured_llm = llm.with_structured_output(TriageReport)
    return _structured_llm


def reset_llm() -> None:
    """测试用：清除缓存的模型实例。"""
    global _structured_llm
    _structured_llm = None


def _guess_test_name(events: list[LogEvent]) -> str:
    for event in events:
        match = _RUNNING_TEST_RE.search(event.raw or "")
        if match:
            return match.group(1)
    return "unknown_test"


def _build_prompt(events: list[LogEvent], similar_cases: list[dict]) -> str:
    log_text = "\n".join(e.raw for e in events)
    cases_text = "\n\n".join(
        f"案例 {i + 1}:\n"
        f"错误码: {item['case'].get('error_code', '')}\n"
        f"组件: {item['case'].get('component', '')}\n"
        f"日志: {item['case'].get('message', '')}\n"
        f"根因: {item['case'].get('root_cause', '')}\n"
        f"修复: {item['case'].get('fix', '')}"
        for i, item in enumerate(similar_cases)
    )
    return f"""你是资深芯片验证工程师。请根据失败日志和相似历史案例，给出根因候选。

要求：
1. 只根据给定证据推断，不要编造日志中不存在的信息。
2. 根因按可能性从高到低排序，最多 3 条。
3. 每条根因都要引用日志证据。
4. 如果证据不足，needs_human_review 设为 true。
5. missing_tests 给出 1-3 条建议补充的测试。

失败日志：
{log_text}

相似历史案例：
{cases_text}
"""


def _fallback_report(events: list[LogEvent], error: Exception) -> TriageReport:
    return TriageReport(
        test_name=_guess_test_name(events),
        failure_type="unknown",
        root_causes=[
            RootCause(
                cause="模型输出解析或调用失败，未能生成有效根因",
                evidence=f"{type(error).__name__}: {str(error)[:200]}",
                confidence=0.0,
            )
        ],
        suggested_fix="模型结构化输出或接口调用失败，请人工复核日志，并检查模型配置 / Key / 网络后重试。",
        missing_tests=["人工复核该失败日志并补充对应的定向用例"],
        needs_human_review=True,
    )


def analyze(events: list[LogEvent], similar_cases: list[dict]) -> TriageReport:
    """调用结构化输出模型；失败重试 1 次，仍失败则返回兜底报告而不是抛异常。"""
    messages = [
        SystemMessage(content="你是芯片验证专家，擅长 UVM 日志分析和根因定位。"),
        HumanMessage(content=_build_prompt(events, similar_cases)),
    ]
    last_error: Exception | None = None
    for _ in range(2):
        try:
            result = get_structured_llm().invoke(messages)
            if isinstance(result, TriageReport):
                return result
            return TriageReport.model_validate(result)
        except Exception as exc:  # noqa: BLE001 - 模型/解析/网络异常统一兜底
            last_error = exc
    return _fallback_report(events, last_error or RuntimeError("unknown error"))
