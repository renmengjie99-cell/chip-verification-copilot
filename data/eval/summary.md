# 全量评测结果（E1）

- 运行日期：2026-12-18
- 模型：`deepseek-chat`（真实调用，非预置回放）
- 数据：**合成数据** `data/logs/`（由 `scripts/make_fake_data.py` 生成），共 10 条样本（全量）
- 评测脚本：`python -m scripts.evaluate`（`approve_ticket=False`，不创建工单）

## 汇总

| 指标 | 结果 | 说明 |
| :--- | :--- | :--- |
| 失败类型准确率 | 10/10 = 100% | 预测 `failure_type` 与标注一致 |
| 根因关键词命中率 | 10/10 = 100% | 任一候选（原因+证据）含任一标注关键词 |
| Top-1 根因关键词命中率 | 10/10 = 100% | 仅看第一条根因候选（更严格口径） |
| JSON/Schema 合法率 | 10/10 = 100% | 结构化输出可解析且非兜底报告 |
| 平均耗时 | 2.65s | 单条端到端墙钟时间（解析 → 检索 → 模型 → 拒绝建单） |
| 总耗时 | 26.53s | 全部样本累计 |

## 按失败类型拆解

| 失败类型 | 样本数 | 类型正确 | 关键词命中 | Top-1 命中 | 平均耗时 |
| :--- | :---: | :---: | :---: | :---: | :---: |
| burst_mismatch | 2 | 2/2 | 2/2 | 2/2 | 3.16s |
| data_mismatch | 2 | 2/2 | 2/2 | 2/2 | 2.26s |
| timeout | 2 | 2/2 | 2/2 | 2/2 | 2.96s |
| reset_race | 2 | 2/2 | 2/2 | 2/2 | 2.72s |
| compile_error | 2 | 2/2 | 2/2 | 2/2 | 2.18s |

## 明细

| # | 日志 | 期望类型 | 预测类型 | 类型 | 关键词 | Top-1 | Schema | 耗时 |
| :---: | :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: |
| 1 | burst_mismatch_00.log | burst_mismatch | burst_mismatch | ✓ | ✓ | ✓ | ✓ | 3.77s |
| 2 | data_mismatch_01.log | data_mismatch | data_mismatch | ✓ | ✓ | ✓ | ✓ | 2.41s |
| 3 | timeout_02.log | timeout | timeout | ✓ | ✓ | ✓ | ✓ | 2.95s |
| 4 | reset_race_03.log | reset_race | reset_race | ✓ | ✓ | ✓ | ✓ | 2.70s |
| 5 | compile_error_04.log | compile_error | compile_error | ✓ | ✓ | ✓ | ✓ | 2.17s |
| 6 | burst_mismatch_05.log | burst_mismatch | burst_mismatch | ✓ | ✓ | ✓ | ✓ | 2.54s |
| 7 | data_mismatch_06.log | data_mismatch | data_mismatch | ✓ | ✓ | ✓ | ✓ | 2.10s |
| 8 | timeout_07.log | timeout | timeout | ✓ | ✓ | ✓ | ✓ | 2.96s |
| 9 | reset_race_08.log | reset_race | reset_race | ✓ | ✓ | ✓ | ✓ | 2.74s |
| 10 | compile_error_09.log | compile_error | compile_error | ✓ | ✓ | ✓ | ✓ | 2.18s |

## 说明与限制

- 数据为 **10 条合成日志**（5 类失败 × 2），由脚本生成，不是真实芯片项目日志；数字只说明链路有效，不代表泛化能力。
- 关键词命中口径较宽松（同义词/英文关键词，如 `burst`、`len`），因此额外报告 Top-1 口径。
- 成功类型 `compile_error` 等关键词（`syntax`/`error`/`endmodule`）可能被模型在证据中直接引用，命中率高不代表根因质量完美。
