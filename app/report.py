def format_report_markdown(report: dict) -> str:
    lines = [
        f"# 验证失败分析：{report['test_name']}",
        "",
        f"**失败类型**：{report['failure_type']}",
        f"**需要人工复核**：{report['needs_human_review']}",
        "",
        "## 根因候选",
    ]
    for i, cause in enumerate(report["root_causes"], 1):
        lines += [
            f"{i}. **{cause['cause']}**（置信度 {cause['confidence']:.2f}）",
            f"   - 证据：{cause['evidence']}",
        ]
    lines += ["", "## 建议修复", report["suggested_fix"], "", "## 建议补充测试"]
    lines += [f"- {test}" for test in report["missing_tests"]]
    return "\n".join(lines)
