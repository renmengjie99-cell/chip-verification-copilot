# 检索评测结果（E2）

- 运行日期：2026-12-18
- 方法：TF-IDF 余弦相似度（`k=3`），查询由日志中 UVM_ERROR/UVM_FATAL 事件拼成（与线上 `parse_node` 一致）
- 数据：**合成数据**，10 份日志 × 10 条历史案例，按同 `error_code` 判定相关（类型映射见脚本）

## 汇总

| 指标 | 结果 | 说明 |
| :--- | :--- | :--- |
| Recall@3 | 10/10 = 100% | 前 3 条历史案例中包含同类案例 |
| Top-1 命中率 | 10/10 = 100% | 第 1 条即为同类案例 |
| 平均检索耗时 | 1.53ms | 仅 TF-IDF 检索 |

## 与 E1 交叉分析

- 已匹配 E1 结果 10 条；检索 Top-3 命中的样本中，根因关键词命中 10/10；检索未命中的样本共 0 条，其中根因关键词命中 0 条。

## 明细

| # | 日志 | 标注类型 | Top-3（id / error_code / score） | Hit@1 | Hit@3 | 耗时 | E1 类型 | E1 关键词 |
| :---: | :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: |
| 1 | burst_mismatch_00.log | burst_mismatch | H006 / AXI_BURST_LEN / 0.60<br>H001 / AXI_BURST_LEN / 0.50<br>H007 / SCB_DATA_MISMATCH / 0.10 | ✓ | ✓ | 2.0ms | ✓ | ✓ |
| 2 | data_mismatch_01.log | data_mismatch | H007 / SCB_DATA_MISMATCH / 0.52<br>H002 / SCB_DATA_MISMATCH / 0.37<br>H006 / AXI_BURST_LEN / 0.05 | ✓ | ✓ | 1.7ms | ✓ | ✓ |
| 3 | timeout_02.log | timeout | H003 / UVM_FATAL_TIMEOUT / 0.44<br>H008 / UVM_FATAL_TIMEOUT / 0.25<br>H009 / RESET_RACE / 0.00 | ✓ | ✓ | 1.5ms | ✓ | ✓ |
| 4 | reset_race_03.log | reset_race | H004 / RESET_RACE / 0.78<br>H009 / RESET_RACE / 0.11<br>H010 / COMPILE_ERROR / 0.00 | ✓ | ✓ | 1.5ms | ✓ | ✓ |
| 5 | compile_error_04.log | compile_error | H005 / COMPILE_ERROR / 0.66<br>H010 / COMPILE_ERROR / 0.10<br>H009 / RESET_RACE / 0.00 | ✓ | ✓ | 1.4ms | ✓ | ✓ |
| 6 | burst_mismatch_05.log | burst_mismatch | H001 / AXI_BURST_LEN / 0.67<br>H006 / AXI_BURST_LEN / 0.50<br>H007 / SCB_DATA_MISMATCH / 0.09 | ✓ | ✓ | 1.4ms | ✓ | ✓ |
| 7 | data_mismatch_06.log | data_mismatch | H002 / SCB_DATA_MISMATCH / 0.50<br>H007 / SCB_DATA_MISMATCH / 0.31<br>H006 / AXI_BURST_LEN / 0.06 | ✓ | ✓ | 1.3ms | ✓ | ✓ |
| 8 | timeout_07.log | timeout | H003 / UVM_FATAL_TIMEOUT / 0.44<br>H008 / UVM_FATAL_TIMEOUT / 0.25<br>H009 / RESET_RACE / 0.00 | ✓ | ✓ | 2.0ms | ✓ | ✓ |
| 9 | reset_race_08.log | reset_race | H004 / RESET_RACE / 0.78<br>H009 / RESET_RACE / 0.11<br>H010 / COMPILE_ERROR / 0.00 | ✓ | ✓ | 1.4ms | ✓ | ✓ |
| 10 | compile_error_09.log | compile_error | H005 / COMPILE_ERROR / 0.66<br>H010 / COMPILE_ERROR / 0.10<br>H009 / RESET_RACE / 0.00 | ✓ | ✓ | 1.1ms | ✓ | ✓ |

## 说明与限制

- 历史案例与日志均为合成数据，TF-IDF 在此数据上属于「同分布」检索，指标高不代表真实项目泛化。
- 历史案例只有 10 条（每类 2 条），Top-3 召回相对容易；后续可扩到更多案例并换 BM25 / 向量混合检索。
