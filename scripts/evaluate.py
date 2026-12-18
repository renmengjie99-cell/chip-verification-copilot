"""全量评测：失败类型准确率、根因关键词命中率、Top-1 命中率、Schema 合法率、耗时。

用法（在项目根目录、已配置 DEEPSEEK_API_KEY）：
    python -m scripts.evaluate                # 默认跑全部 10 条
    python -m scripts.evaluate --limit 3      # 只跑前 3 条

产物：
    data/eval/results.json
    data/eval/summary.md
"""
from __future__ import annotations

import argparse
import json
import time
from datetime import date
from pathlib import Path

from app import config
from app.models import TriageReport
from app.service import triage_log_file


def _cause_text(report: dict, top_only: bool = False) -> str:
    causes = report.get("root_causes") or []
    if top_only:
        causes = causes[:1]
    return " ".join(
        f"{c.get('cause', '')} {c.get('evidence', '')}" for c in causes if isinstance(c, dict)
    ).lower()


def keyword_hit(report: dict, keywords: list[str]) -> bool:
    """任一置信度的根因候选（原因 + 证据）中出现任一关键词即命中。"""
    text = _cause_text(report)
    return any(str(k).lower() in text for k in keywords)


def top1_keyword_hit(report: dict, keywords: list[str]) -> bool:
    """仅看第一条根因候选是否命中关键词（更严格口径）。"""
    text = _cause_text(report, top_only=True)
    return any(str(k).lower() in text for k in keywords)


def is_fallback_report(report: dict) -> bool:
    causes = report.get("root_causes") or []
    return bool(
        report.get("failure_type") == "unknown"
        and causes
        and isinstance(causes[0], dict)
        and "模型输出解析或调用失败" in str(causes[0].get("cause", ""))
    )


def schema_valid(report: dict) -> bool:
    """结构化输出可解析、字段完整，且不是 analyzer 的解析失败兜底报告。"""
    try:
        TriageReport.model_validate(report)
    except Exception:
        return False
    return not is_fallback_report(report)


def _load_ground_truth() -> list[dict]:
    path = Path(config.GROUND_TRUTH_PATH)
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def _pct(num: int, den: int) -> str:
    return f"{(num / den * 100):.0f}%" if den else "0%"


def _write_summary_md(out_path: Path, payload: dict) -> None:
    meta = payload["meta"]
    s = payload["summary"]
    lines = [
        "# 全量评测结果（E1）",
        "",
        f"- 运行日期：{meta['generated_at'][:10]}",
        f"- 模型：`{meta['model']}`（真实调用，非预置回放）",
        f"- 数据：**合成数据** `data/logs/`（由 `scripts/make_fake_data.py` 生成），共 {meta['n']} 条样本"
        + (f"（本次只跑前 {meta['limit']} 条）" if meta.get("limit") else "（全量）"),
        "- 评测脚本：`python -m scripts.evaluate`（`approve_ticket=False`，不创建工单）",
        "",
        "## 汇总",
        "",
        "| 指标 | 结果 | 说明 |",
        "| :--- | :--- | :--- |",
        f"| 失败类型准确率 | {s['type_ok']}/{s['total']} = {_pct(s['type_ok'], s['total'])} | 预测 `failure_type` 与标注一致 |",
        f"| 根因关键词命中率 | {s['cause_ok']}/{s['total']} = {_pct(s['cause_ok'], s['total'])} | 任一候选（原因+证据）含任一标注关键词 |",
        f"| Top-1 根因关键词命中率 | {s['top1_ok']}/{s['total']} = {_pct(s['top1_ok'], s['total'])} | 仅看第一条根因候选（更严格口径） |",
        f"| JSON/Schema 合法率 | {s['schema_ok']}/{s['total']} = {_pct(s['schema_ok'], s['total'])} | 结构化输出可解析且非兜底报告 |",
        f"| 平均耗时 | {s['avg_seconds']:.2f}s | 单条端到端墙钟时间（解析 → 检索 → 模型 → 拒绝建单） |",
        f"| 总耗时 | {s['total_seconds']:.2f}s | 全部样本累计 |",
        "",
        "## 按失败类型拆解",
        "",
        "| 失败类型 | 样本数 | 类型正确 | 关键词命中 | Top-1 命中 | 平均耗时 |",
        "| :--- | :---: | :---: | :---: | :---: | :---: |",
    ]
    for ftype, g in s["by_failure_type"].items():
        lines.append(
            f"| {ftype} | {g['count']} | {g['type_ok']}/{g['count']} | "
            f"{g['cause_ok']}/{g['count']} | {g['top1_ok']}/{g['count']} | {g['avg_seconds']:.2f}s |"
        )
    lines += [
        "",
        "## 明细",
        "",
        "| # | 日志 | 期望类型 | 预测类型 | 类型 | 关键词 | Top-1 | Schema | 耗时 |",
        "| :---: | :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: |",
    ]
    for row in payload["items"]:
        mark = lambda ok: "✓" if ok else "✗"  # noqa: E731
        lines.append(
            f"| {row['index']} | {Path(row['log']).name} | {row['expected']} | {row['predicted']} | "
            f"{mark(row['type_ok'])} | {mark(row['cause_ok'])} | {mark(row['top1_cause_ok'])} | "
            f"{mark(row['schema_ok'])} | {row['seconds']:.2f}s |"
        )
    s = payload["summary"]
    lines += [
        "",
        "## 说明与限制",
        "",
        "- 数据为 **10 条合成日志**（5 类失败 × 2），由脚本生成，不是真实芯片项目日志；数字只说明链路有效，不代表泛化能力。",
        "- 关键词命中口径较宽松（同义词/英文关键词，如 `burst`、`len`），因此额外报告 Top-1 口径。",
        "- 成功类型 `compile_error` 等关键词（`syntax`/`error`/`endmodule`）可能被模型在证据中直接引用，命中率高不代表根因质量完美。",
    ]
    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main(limit: int = 0) -> int:
    if config.DEMO_MODE:
        print("当前为演示模式（未配置 DEEPSEEK_API_KEY 或 DEMO_MODE=1），无法做真实模型评测。")
        print("请先在 .env 配置有效的 DEEPSEEK_API_KEY 后重试。")
        return 1

    items = _load_ground_truth()
    if limit and limit > 0:
        items = items[:limit]
    if not items:
        print("ground_truth 为空")
        return 1

    rows = []
    type_ok = cause_ok = top1_ok = schema_ok = 0
    total_time = 0.0
    groups: dict[str, dict] = {}

    for idx, item in enumerate(items, 1):
        log_path = Path(config.PROJECT_ROOT) / str(item["log_path"]).replace("\\", "/")
        keywords = item["root_cause_keywords"]
        started = time.perf_counter()
        try:
            result = triage_log_file(str(log_path), approve_ticket=False)
            report = result.get("report") or {}
        except Exception as exc:  # noqa: BLE001 - 单条失败也继续评测并如实记录
            report = {}
            error_note = f"{type(exc).__name__}: {exc}"
        else:
            error_note = None
        elapsed = time.perf_counter() - started
        total_time += elapsed

        ok_type = report.get("failure_type") == item["failure_type"]
        ok_cause = keyword_hit(report, keywords) if report else False
        ok_top1 = top1_keyword_hit(report, keywords) if report else False
        ok_schema = schema_valid(report) if report else False

        type_ok += int(ok_type)
        cause_ok += int(ok_cause)
        top1_ok += int(ok_top1)
        schema_ok += int(ok_schema)

        row = {
            "index": idx,
            "log": item["log_path"],
            "expected": item["failure_type"],
            "predicted": report.get("failure_type"),
            "type_ok": bool(ok_type),
            "cause_ok": bool(ok_cause),
            "top1_cause_ok": bool(ok_top1),
            "schema_ok": bool(ok_schema),
            "seconds": round(elapsed, 2),
            "root_cause_count": len(report.get("root_causes") or []),
        }
        if error_note:
            row["error"] = error_note
        rows.append(row)

        group = groups.setdefault(
            item["failure_type"],
            {"count": 0, "type_ok": 0, "cause_ok": 0, "top1_ok": 0, "seconds": 0.0},
        )
        group["count"] += 1
        group["type_ok"] += int(ok_type)
        group["cause_ok"] += int(ok_cause)
        group["top1_ok"] += int(ok_top1)
        group["seconds"] += elapsed

        print(
            f"[{idx}/{len(items)}] {Path(item['log_path']).name}: expected={item['failure_type']} "
            f"predicted={row['predicted']} type={'OK' if ok_type else 'MISS'} "
            f"cause={'OK' if ok_cause else 'MISS'} top1={'OK' if ok_top1 else 'MISS'} "
            f"schema={'OK' if ok_schema else 'FAIL'} {elapsed:.2f}s",
            flush=True,
        )

    n = len(items)
    by_type = {}
    for ftype, g in groups.items():
        by_type[ftype] = {
            "count": g["count"],
            "type_ok": g["type_ok"],
            "cause_ok": g["cause_ok"],
            "top1_ok": g["top1_ok"],
            "avg_seconds": round(g["seconds"] / g["count"], 2),
        }

    payload = {
        "meta": {
            "generated_at": date.today().isoformat(),
            "model": config.LLM_MODEL,
            "data": "synthetic logs in data/logs (generated by scripts/make_fake_data.py)",
            "limit": limit,
            "n": n,
        },
        "summary": {
            "total": n,
            "type_ok": type_ok,
            "type_accuracy": round(type_ok / n, 4),
            "cause_ok": cause_ok,
            "cause_keyword_hit_rate": round(cause_ok / n, 4),
            "top1_ok": top1_ok,
            "top1_keyword_hit_rate": round(top1_ok / n, 4),
            "schema_ok": schema_ok,
            "schema_valid_rate": round(schema_ok / n, 4),
            "avg_seconds": round(total_time / n, 2),
            "total_seconds": round(total_time, 2),
            "by_failure_type": by_type,
        },
        "items": rows,
    }

    eval_dir = Path(config.DATA_DIR) / "eval"
    eval_dir.mkdir(parents=True, exist_ok=True)
    results_path = eval_dir / "results.json"
    summary_path = eval_dir / "summary.md"
    results_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    _write_summary_md(summary_path, payload)

    print()
    print(f"样本数: {n}")
    print(f"失败类型准确率: {type_ok}/{n} = {_pct(type_ok, n)}")
    print(f"根因关键词命中率: {cause_ok}/{n} = {_pct(cause_ok, n)}")
    print(f"Top-1 根因关键词命中率: {top1_ok}/{n} = {_pct(top1_ok, n)}")
    print(f"JSON/Schema 合法率: {schema_ok}/{n} = {_pct(schema_ok, n)}")
    print(f"平均耗时: {total_time / n:.2f}s（总 {total_time:.2f}s）")
    print(f"结果: {results_path}")
    print(f"报告: {summary_path}")
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="芯片验证 Copilot 全量评测")
    parser.add_argument("--limit", type=int, default=0, help="只跑前 N 条；默认 0 表示全部")
    args = parser.parse_args()
    raise SystemExit(main(args.limit))
