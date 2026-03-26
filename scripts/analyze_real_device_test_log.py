#!/usr/bin/env python3
"""
汇总真实设备单项控制测试日志。

输入 deepstream-app 输出日志，提取 [cuav][real-test][summary] 行，
给出每个测试项的有效/无效/不确定结论。
"""

from __future__ import annotations

import argparse
import pathlib
import re
import sys
from dataclasses import dataclass
from typing import Dict


SUMMARY_RE = re.compile(
    r"\[cuav\]\[real-test\]\[summary\]\s+item=(?P<item>\S+)\s+"
    r"sent=(?P<sent>\d+)\s+effective=(?P<effective>\d+)\s+"
    r"ineffective=(?P<ineffective>\d+)\s+uncertain=(?P<uncertain>\d+)\s+"
    r"max_delta_h=(?P<delta_h>[-+]?\d+(?:\.\d+)?)\s+"
    r"max_delta_v=(?P<delta_v>[-+]?\d+(?:\.\d+)?)\s+"
    r"max_delta_focal=(?P<delta_focal>[-+]?\d+(?:\.\d+)?)"
)


@dataclass
class Summary:
    item: str
    sent: int
    effective: int
    ineffective: int
    uncertain: int
    delta_h: float
    delta_v: float
    delta_focal: float

    @property
    def verdict(self) -> str:
        if self.effective > 0:
            return "有效"
        if self.ineffective > 0 and self.effective == 0:
            return "无效"
        return "不确定"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="汇总真实设备单项控制测试日志")
    parser.add_argument("logfile", help="deepstream-app 输出日志文件路径")
    return parser.parse_args()


def load_summaries(path: pathlib.Path) -> Dict[str, Summary]:
    summaries: Dict[str, Summary] = {}
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        match = SUMMARY_RE.search(line)
        if not match:
            continue
        summaries[match.group("item")] = Summary(
            item=match.group("item"),
            sent=int(match.group("sent")),
            effective=int(match.group("effective")),
            ineffective=int(match.group("ineffective")),
            uncertain=int(match.group("uncertain")),
            delta_h=float(match.group("delta_h")),
            delta_v=float(match.group("delta_v")),
            delta_focal=float(match.group("delta_focal")),
        )
    return summaries


def main() -> int:
    args = parse_args()
    log_path = pathlib.Path(args.logfile)
    if not log_path.is_file():
        print(f"[ERROR] 日志文件不存在: {log_path}", file=sys.stderr)
        return 1

    summaries = load_summaries(log_path)
    if not summaries:
        print("[ERROR] 未找到 [cuav][real-test][summary] 日志，请确认真实设备测试模式是否已开启。", file=sys.stderr)
        return 2

    print("真实设备单项控制测试结果")
    print("=" * 32)
    for item in ("servo_h", "servo_v", "visible_focal", "infrared_focal"):
        summary = summaries.get(item)
        if not summary:
            print(f"- {item}: 缺少汇总日志")
            continue
        print(
            f"- {item}: {summary.verdict} | sent={summary.sent} "
            f"effective={summary.effective} ineffective={summary.ineffective} "
            f"uncertain={summary.uncertain} "
            f"max_delta_h={summary.delta_h:.2f} max_delta_v={summary.delta_v:.2f} "
            f"max_delta_focal={summary.delta_focal:.1f}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
