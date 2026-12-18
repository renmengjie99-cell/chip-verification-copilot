"""检索评测：TF-IDF Top-3 历史案例召回率（Recall@3 / Top-1），并与 E1 结果交叉分析。

用法（在项目根目录）：
    python -m scripts.evaluate_retrieval

产物：
    data/eval/retrieval_results.json
    data/eval/retrieval_summary.md
"""
from __future__ import annotations

import json
import time
from datetime import date
from pathlib import Path

from app import config
from app.log_parser import error_events, parse_log_file
from app.retrieval import HistoryRetriever, load_history

# 标注失败类型 -> 历史案例中同类的 error_code
FAILURE_TYPE_TO_CODES = {
    "burst_mismatch": {"AXI_BURST_LEN"},
    "data_mismatch": {"SCB_DATA_MISMATCH"},
    "timeout": {"UVM_FATAL_TIMEOUT"},
    "reset_race": {"RESET_RACE"},
    "compile_error": {"COMPILE_ERROR"},
}


def _load_ground_truth() -> list[dict]:
    path = Path(config.GROUND_TRUTH_PATH)
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def _load_eval_results() -> dict[str, dict]:
    path = Path(config.DATA_DIR) / "eval" / "results.json"
    if not path.is_file():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        return {item["log"]: item for item in payload.get("items", [])}
    except Exception:
        return {}


def _pct(num: int, den: int) -> str:
    return f"{(num / den * 100):.0f}%" if den else "0%"


def main() -> int:
    items = _load_ground_truth()
    if not items:
        print("ground_truth 为空")
        return 1
    retriever = HistoryRetriever(load_history(config.HISTORY_PATH))
    eval_map = _load_eval_results()

    rows = []
    hit1 = hit3 = 0
    total_sec = 0.0
    retrieved_counts: dict[str, int] = {}
    for idx, item in enumerate(items, 1):
        log_path = Path(config.PROJECT_ROOT) / str(item["log_path"]).replace("\\", "/")
        events = parse_log_file(log_path)
        errors = error_events(events)
        query = "\n".join(e.raw for e in errors)

        started = time.perf_counter()
        results = retriever.search(query, k=3)
        elapsed = time.perf_counter() - started
        total_sec += elapsed

        expected_type = item["failure_type"]
        relevant_codes = FAILURE_TYPE_TO_CODES.get(expected_type, set())
        top3 = [
            {
                "rank": rank,
                "id": r["case"].get("id"),
                "error_code": r["case"].get("error_code"),
                "score": round(float(r["score"]), 4),
            }
            for rank, r in enumerate(results, 1)
        ]
        codes = [x["error_code"] for x in top3]
        ok1 = bool(codes[:1] and codes[0] in relevant_codes)
        ok3 = any(code in relevant_codes for code in codes)
        hit1 += int(ok1)
        hit3 += int(ok3)
        for x in top3:
            retrieved_counts[x["id"]] = retrieved_counts.get(x["id"], 0) + 1

        e1 = eval_map.get(item["log_path"], {})
        row = {
            "index": idx,
            "log": item["log_path"],
            "expected_type": expected_type,
            "relevant_codes": sorted(relevant_codes),
            "top3": top3,
            "hit_at_1": ok1,
            "hit_at_3": ok3,
            "seconds": round(elapsed, 4),
        }
        if e1:
            row["e1_type_ok"] = e1.get("type_ok")
            row["e1_cause_ok"] = e1.get("cause_ok")
            row["e1_top1_cause_ok"] = e1.get("top1_cause_ok")
        rows.append(row)
        print(
            f"[{idx}/{len(items)}] {Path(item['log_path']).name}: expected={expected_type} "
            f"top3={', '.join(codes)} hit@1={'OK' if ok1 else 'MISS'} hit@3={'OK' if ok3 else 'MISS'} "
            f"{elapsed * 1000:.1f}ms",
            flush=True,
        )

    n = len(items)
    avg_ms = total_sec / n * 1000

    # 与 E1 的交叉统计
    cross = {"available": bool(eval_map), "with_eval": 0, "hit3_cause_ok": 0, "hit3_total": 0}
    if eval_map:
        joined = [r for r in rows if "e1_cause_ok" in r]
        cross["with_eval"] = len(joined)
        cross["hit3_total"] = len(joined)
        cross["hit3_cause_ok"] = sum(1 for r in joined if r["hit_at_3"] and r["e1_cause_ok"])
        cross["miss3_total"] = sum(1 for r in joined if not r["hit_at_3"])
        cross["miss3_cause_ok"] = sum(1 for r in joined if not r["hit_at_3"] and r["e1_cause_ok"])

    payload = {
        "meta": {
            "generated_at": date.today().isoformat(),
            "method": "TF-IDF (scikit-learn) cosine similarity, k=3",
            "data": "synthetic logs in data/logs vs synthetic history in data/history.jsonl",
            "n": n,
        },
        "summary": {
            "total": n,
            "top1_ok": hit1,
            "top1_accuracy": round(hit1 / n, 4),
            "recall_at_3": round(hit3 / n, 4),
            "hit_at_3": hit3,
            "avg_ms": round(avg_ms, 2),
            "cross_with_e1": cross,
        },
        "items": rows,
    }

    eval_dir = Path(config.DATA_DIR) / "eval"
    eval_dir.mkdir(parents=True, exist_ok=True)
    results_path = eval_dir / "retrieval_results.json"
    summary_path = eval_dir / "retrieval_summary.md"
    results_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    lines = [
        "# 检索评测结果（E2）",
        "",
        f"- 运行日期：{date.today().isoformat()}",
        "- 方法：TF-IDF 余弦相似度（`k=3`），查询由日志中 UVM_ERROR/UVM_FATAL 事件拼成（与线上 `parse_node` 一致）",
        f"- 数据：**合成数据**，{n} 份日志 × 10 条历史案例，按同 `error_code` 判定相关（类型映射见脚本）",
        "",
        "## 汇总",
        "",
        "| 指标 | 结果 | 说明 |",
        "| :--- | :--- | :--- |",
        f"| Recall@3 | {hit3}/{n} = {_pct(hit3, n)} | 前 3 条历史案例中包含同类案例 |",
        f"| Top-1 命中率 | {hit1}/{n} = {_pct(hit1, n)} | 第 1 条即为同类案例 |",
        f"| 平均检索耗时 | {avg_ms:.2f}ms | 仅 TF-IDF 检索 |",
        "",
        "## 与 E1 交叉分析",
        "",
    ]
    if eval_map:
        lines += [
            f"- 已匹配 E1 结果 {cross['with_eval']} 条；检索 Top-3 命中的样本中，根因关键词命中 {cross['hit3_cause_ok']}/{cross['hit3_total']}；"
            f"检索未命中的样本共 {cross.get('miss3_total', 0)} 条，其中根因关键词命中 {cross.get('miss3_cause_ok', 0)} 条。",
        ]
    else:
        lines += ["- 未找到 `data/eval/results.json`，请先运行 `python -m scripts.evaluate` 后再做交叉分析。"]
    lines += [
        "",
        "## 明细",
        "",
        "| # | 日志 | 标注类型 | Top-3（id / error_code / score） | Hit@1 | Hit@3 | 耗时 | E1 类型 | E1 关键词 |",
        "| :---: | :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: |",
    ]
    for r in rows:
        top3_str = "<br>".join(
            f"{x['id']} / {x['error_code']} / {x['score']:.2f}" for x in r["top3"]
        )
        e1_type = ("✓" if r.get("e1_type_ok") else "✗") if "e1_type_ok" in r else "-"
        e1_cause = ("✓" if r.get("e1_cause_ok") else "✗") if "e1_cause_ok" in r else "-"
        lines.append(
            f"| {r['index']} | {Path(r['log']).name} | {r['expected_type']} | {top3_str} | "
            f"{'✓' if r['hit_at_1'] else '✗'} | {'✓' if r['hit_at_3'] else '✗'} | "
            f"{r['seconds'] * 1000:.1f}ms | {e1_type} | {e1_cause} |"
        )
    lines += [
        "",
        "## 说明与限制",
        "",
        "- 历史案例与日志均为合成数据，TF-IDF 在此数据上属于「同分布」检索，指标高不代表真实项目泛化。",
        "- 历史案例只有 10 条（每类 2 条），Top-3 召回相对容易；后续可扩到更多案例并换 BM25 / 向量混合检索。",
    ]
    summary_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    print()
    print(f"样本数: {n}")
    print(f"Recall@3: {hit3}/{n} = {_pct(hit3, n)}")
    print(f"Top-1 命中率: {hit1}/{n} = {_pct(hit1, n)}")
    print(f"平均检索耗时: {avg_ms:.2f}ms")
    print(f"结果: {results_path}")
    print(f"报告: {summary_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
