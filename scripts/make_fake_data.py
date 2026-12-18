"""生成用于教学的合成 UVM 日志、历史案例和评测集。"""
import json
import random
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOGS = ROOT / "data" / "logs"
EVAL = ROOT / "data" / "eval"
LOGS.mkdir(parents=True, exist_ok=True)
EVAL.mkdir(parents=True, exist_ok=True)

HISTORY = [
    {
        "id": "H001",
        "error_code": "AXI_BURST_LEN",
        "component": "uvm_test_top.env.axi_agent.monitor",
        "message": "Unexpected burst length: exp=4 got=8",
        "root_cause": "AXI 驱动在窄传输场景下把 burst length 配置成了 8，与测试期望的 4 不一致",
        "fix": "检查 axi_driver 的 burst_len 计算，窄传输时按 bytes_per_beat 换算",
        "tests": ["axi_narrow_burst_test", "axi_unaligned_burst_test"],
    },
    {
        "id": "H002",
        "error_code": "SCB_DATA_MISMATCH",
        "component": "uvm_test_top.env.scoreboard",
        "message": "Mismatch at addr=0x1000 exp=0xdeadbeef got=0x00000000",
        "root_cause": "DUT 在读地址 0x1000 时返回 0，可能是 memory model 未初始化或读使能时序错误",
        "fix": "检查 memory model 初始化顺序和 read_en 时序，确认复位后先写后读",
        "tests": ["mem_init_test", "read_after_write_test"],
    },
    {
        "id": "H003",
        "error_code": "UVM_FATAL_TIMEOUT",
        "component": "uvm_test_top.env",
        "message": "Timeout waiting for response",
        "root_cause": "scoreboard 等待 DUT 响应超时，可能是 monitor 没有采样到 valid 信号或 DUT 卡死",
        "fix": "检查 monitor 的采样时钟和 valid 握手，必要时增加超时时间并打印 DUT 状态",
        "tests": ["timeout_recovery_test", "monitor_sampling_test"],
    },
    {
        "id": "H004",
        "error_code": "RESET_RACE",
        "component": "uvm_test_top.env.reset_agent",
        "message": "Reset released before clock stable",
        "root_cause": "复位释放与时钟稳定之间存在竞争，DUT 在时钟未稳定时开始采样",
        "fix": "在 reset sequence 中增加时钟稳定等待，复位释放后插入若干空闲周期",
        "tests": ["reset_clock_stability_test"],
    },
    {
        "id": "H005",
        "error_code": "COMPILE_ERROR",
        "component": "tb_top",
        "message": "syntax error near 'endmodule'",
        "root_cause": "Testbench 文件缺少 endcase 或括号不匹配，导致 endmodule 解析失败",
        "fix": "根据编译器行号检查最近修改的 case/begin-end 块",
        "tests": ["compile_smoke_test"],
    },
    {
        "id": "H006",
        "error_code": "AXI_BURST_LEN",
        "component": "uvm_test_top.env.axi_agent.driver",
        "message": "Unexpected burst length: exp=8 got=4",
        "root_cause": "驱动在宽传输场景下把 burst length 算小，未考虑数据位宽",
        "fix": "按总线位宽重新计算 burst_len，并补充宽传输用例",
        "tests": ["axi_wide_burst_test"],
    },
    {
        "id": "H007",
        "error_code": "SCB_DATA_MISMATCH",
        "component": "uvm_test_top.env.scoreboard",
        "message": "Mismatch at addr=0x2000 exp=0x12345678 got=0x12345679",
        "root_cause": "低位数据错误，可能是 byte lane 选择或大小端配置不一致",
        "fix": "检查 byte enable 和 endianness 配置，核对 scoreboard 的期望值生成逻辑",
        "tests": ["byte_lane_test", "endianness_test"],
    },
    {
        "id": "H008",
        "error_code": "UVM_FATAL_TIMEOUT",
        "component": "uvm_test_top.env.axi_agent.monitor",
        "message": "Timeout waiting for bresp",
        "root_cause": "写响应通道没有返回 bresp，可能是 driver 未发送写请求或 DUT 未响应",
        "fix": "检查 driver 的写请求握手和 DUT 的 bresp 生成逻辑",
        "tests": ["write_response_test"],
    },
    {
        "id": "H009",
        "error_code": "RESET_RACE",
        "component": "uvm_test_top.env.reset_agent",
        "message": "Reset asserted during transaction",
        "root_cause": "复位在事务进行中被拉低，导致事务被截断",
        "fix": "复位 sequence 应等待所有 outstanding transaction 完成",
        "tests": ["reset_during_transaction_test"],
    },
    {
        "id": "H010",
        "error_code": "COMPILE_ERROR",
        "component": "tb_top",
        "message": "undeclared identifier 'axi_if'",
        "root_cause": "接口实例未导入或拼写错误，axi_if 未在 tb_top 中声明",
        "fix": "检查 interface 的 import 和实例化名称",
        "tests": ["compile_smoke_test"],
    },
]

TEMPLATES = [
    {
        "type": "burst_mismatch",
        "test": "axi_burst_test",
        "component": "uvm_test_top.env.axi_agent.monitor",
        "tag": "AXI_MON",
        "msg": "Unexpected burst length: exp={exp} got={got}",
        "severity": "UVM_ERROR",
        "keywords": ["burst", "len"],
    },
    {
        "type": "data_mismatch",
        "test": "axi_scoreboard_test",
        "component": "uvm_test_top.env.scoreboard",
        "tag": "SCB",
        "msg": "Mismatch at addr={addr} exp={exp_data} got={got_data}",
        "severity": "UVM_ERROR",
        "keywords": ["mismatch", "data", "scoreboard"],
    },
    {
        "type": "timeout",
        "test": "axi_timeout_test",
        "component": "uvm_test_top.env",
        "tag": "TIMEOUT",
        "msg": "Timeout waiting for response",
        "severity": "UVM_FATAL",
        "keywords": ["timeout", "response"],
    },
    {
        "type": "reset_race",
        "test": "reset_race_test",
        "component": "uvm_test_top.env.reset_agent",
        "tag": "RST",
        "msg": "Reset released before clock stable",
        "severity": "UVM_ERROR",
        "keywords": ["reset", "clock"],
    },
    {
        "type": "compile_error",
        "test": "compile_smoke_test",
        "component": "tb_top",
        "tag": "COMP",
        "msg": "syntax error near 'endmodule'",
        "severity": "ERROR",
        "keywords": ["syntax", "error", "endmodule"],
    },
]


def main() -> None:
    random.seed(42)
    for old in LOGS.glob("*.log"):
        old.unlink()
    ground_truth = []
    for i in range(10):
        tpl = TEMPLATES[i % len(TEMPLATES)]
        exp = random.choice([4, 8, 16])
        got = 8 if exp == 4 else 4
        addr = random.choice(["0x1000", "0x2000", "0x3000"])
        exp_data = random.choice(["0xdeadbeef", "0x12345678"])
        got_data = "0x00000000" if i % 2 == 0 else "0x12345679"
        msg = tpl["msg"].format(
            exp=exp, got=got, addr=addr, exp_data=exp_data, got_data=got_data
        )
        log_path = LOGS / f"{tpl['type']}_{i:02d}.log"
        lines = [
            f"[2026-11-19 10:00:01.000] UVM_INFO  @ 0: reporter [RNTST] Running test {tpl['test']}...",
            f"[2026-11-19 10:00:01.100] UVM_INFO  @ 10: {tpl['component']} [DRV] Starting transaction",
            f"[2026-11-19 10:00:02.000] {tpl['severity']} @ 100: {tpl['component']} [{tpl['tag']}] {msg}",
        ]
        if tpl["type"] in {"burst_mismatch", "data_mismatch"}:
            lines.append(
                f"[2026-11-19 10:00:02.100] UVM_ERROR @ 110: uvm_test_top.env.scoreboard [SCB] Check failed"
            )
        if tpl["type"] == "timeout":
            lines.append(
                "[2026-11-19 10:00:03.000] UVM_FATAL @ 200: uvm_test_top.env [TIMEOUT] Timeout waiting for response"
            )
        log_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        ground_truth.append(
            {
                "log_path": log_path.relative_to(ROOT).as_posix(),
                "failure_type": tpl["type"],
                "root_cause_keywords": tpl["keywords"],
            }
        )

    with open(ROOT / "data" / "history.jsonl", "w", encoding="utf-8") as f:
        for case in HISTORY:
            f.write(json.dumps(case, ensure_ascii=False) + "\n")

    with open(EVAL / "ground_truth.jsonl", "w", encoding="utf-8") as f:
        for item in ground_truth:
            f.write(json.dumps(item, ensure_ascii=False) + "\n")

    print(f"生成日志 {len(ground_truth)} 个，历史案例 {len(HISTORY)} 条")


if __name__ == "__main__":
    main()
