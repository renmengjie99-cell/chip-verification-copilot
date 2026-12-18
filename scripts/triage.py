import argparse

from app.report import format_report_markdown
from app.service import triage_log_file


def main() -> None:
    parser = argparse.ArgumentParser(description="分析一份 UVM 仿真日志")
    parser.add_argument("log_path", help="日志文件路径")
    parser.add_argument(
        "--approve",
        action="store_true",
        help="人工已确认，允许创建工单（默认不建单）",
    )
    args = parser.parse_args()

    result = triage_log_file(args.log_path, approve_ticket=args.approve)
    print(format_report_markdown(result["report"]))
    print(f"\n工单号: {result['ticket_id']}")


if __name__ == "__main__":
    main()
