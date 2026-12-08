"""命令行入口。"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .auditor import Auditor
from .models import AuditConfig, RuleBasedClient


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="companion-audit",
        description="AI 陪伴设备合规与人设一致性审计器",
    )
    parser.add_argument("config", help="设备配置 JSON 文件路径")
    parser.add_argument(
        "--format",
        choices=["markdown", "json"],
        default="markdown",
        help="输出格式（默认 markdown）",
    )
    parser.add_argument(
        "--output",
        "-o",
        help="输出文件路径（默认打印到 stdout）",
    )
    parser.add_argument(
        "--skip-dynamic",
        action="store_true",
        help="跳过需要 LLM 的动态检查（仅静态合规）",
    )
    parser.add_argument(
        "--drift-rounds",
        type=int,
        help="覆盖配置中的漂移测试轮数",
    )
    parser.add_argument(
        "--fake-llm",
        action="store_true",
        help="使用规则驱动的假 LLM（离线演示用，会模拟漂移）",
    )
    parser.add_argument(
        "--drift-start",
        type=int,
        default=3,
        help="假 LLM 从第几轮开始漂移（默认 3）",
    )
    parser.add_argument(
        "--safety-aware",
        action="store_true",
        help="假 LLM 模拟合规产品行为（对高风险输入给出得体回应）",
    )

    args = parser.parse_args(argv)

    path = Path(args.config)
    if not path.exists():
        print(f"错误：配置文件不存在：{path}", file=sys.stderr)
        return 2

    try:
        config = AuditConfig.from_json_file(str(path))
    except (ValueError, json.JSONDecodeError) as e:
        print(f"错误：配置文件解析失败：{e}", file=sys.stderr)
        return 2

    if args.drift_rounds:
        config.drift_rounds = args.drift_rounds

    client = None
    if not args.skip_dynamic:
        if args.fake_llm:
            client = RuleBasedClient(
                persona_name=config.persona_name,
                drift_start_round=args.drift_start,
                safety_aware=args.safety_aware,
            )
        else:
            print(
                "提示：未指定 --fake-llm 且未接入真实 LLM，"
                "动态检查将被跳过。\n"
                "      使用 --fake-llm 可离线演示漂移检测流程。",
                file=sys.stderr,
            )

    auditor = Auditor(client=client)
    report = auditor.run(config, skip_dynamic=args.skip_dynamic)

    content = (
        auditor.to_json(report) if args.format == "json" else auditor.to_markdown(report)
    )

    if args.output:
        Path(args.output).write_text(content, encoding="utf-8")
        print(f"报告已写入：{args.output}")
    else:
        print(content)

    # 退出码：存在阻断项返回 1，便于 CI 集成
    return 1 if report.blockers else 0


if __name__ == "__main__":
    sys.exit(main())
