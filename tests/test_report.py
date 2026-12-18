from app.report import format_report_markdown


def test_format_report_markdown_sections():
    report = {
        "test_name": "axi_burst_test",
        "failure_type": "burst_mismatch",
        "root_causes": [
            {
                "cause": "driver burst_len 配置错误",
                "evidence": "Unexpected burst length: exp=16 got=4",
                "confidence": 0.6,
            }
        ],
        "suggested_fix": "检查 burst_len 计算",
        "missing_tests": ["宽传输 burst_len 用例", "窄传输 burst_len 用例"],
        "needs_human_review": True,
    }
    md = format_report_markdown(report)
    for needle in (
        "验证失败分析：axi_burst_test",
        "burst_mismatch",
        "根因候选",
        "driver burst_len 配置错误",
        "置信度 0.60",
        "证据：Unexpected burst length: exp=16 got=4",
        "建议修复",
        "检查 burst_len 计算",
        "建议补充测试",
        "宽传输 burst_len 用例",
    ):
        assert needle in md
