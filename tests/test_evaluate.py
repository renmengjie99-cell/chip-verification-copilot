from scripts.evaluate import (
    is_fallback_report,
    keyword_hit,
    schema_valid,
    top1_keyword_hit,
)


def _report(first_cause: str, second_cause: str) -> dict:
    return {
        "test_name": "axi_timeout_test",
        "failure_type": "timeout",
        "root_causes": [
            {"cause": first_cause, "evidence": "Timeout waiting for response", "confidence": 0.5},
            {"cause": second_cause, "evidence": "burst length mismatch", "confidence": 0.3},
        ],
        "suggested_fix": "check DUT",
        "missing_tests": ["timeout test"],
        "needs_human_review": True,
    }


def test_keyword_hit_any_vs_top1():
    report = _report("DUT 未响应", "burst length 配置错误")
    assert keyword_hit(report, ["burst"]) is True
    assert top1_keyword_hit(report, ["burst"]) is False
    assert top1_keyword_hit(report, ["response"]) is True


def test_schema_valid_and_fallback_detection():
    good = _report("DUT 未响应", "monitor 配置错误")
    assert schema_valid(good) is True
    assert is_fallback_report(good) is False

    fallback = {
        "test_name": "unknown_test",
        "failure_type": "unknown",
        "root_causes": [
            {
                "cause": "模型输出解析或调用失败，未能生成有效根因",
                "evidence": "ValueError: bad json",
                "confidence": 0.0,
            }
        ],
        "suggested_fix": "retry",
        "missing_tests": ["manual review"],
        "needs_human_review": True,
    }
    assert is_fallback_report(fallback) is True
    assert schema_valid(fallback) is False
    assert schema_valid({"failure_type": "timeout"}) is False
