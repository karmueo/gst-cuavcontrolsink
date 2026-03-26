#!/usr/bin/env python3
"""
接收并校验 deepstream-app 发送的 C-UAV 控制测试报文。

默认监听测试组播 239.255.88.51:18003，避免打到真实设备。
"""

import argparse
import json
import socket
import struct
import subprocess
import sys
import time
from typing import Any, Dict, List, Optional, Tuple


DEFAULT_GROUP = "239.255.88.51"
DEFAULT_PORT = 18003
MSG_ID_CMD = 0x7101
MSG_ID_EO_SERVO = 0x7204
MSG_ID_EO_PT = 0x7205
MSG_ID_IR = 0x7206


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="C-UAV 控制测试接收器")
    parser.add_argument("--group", default=DEFAULT_GROUP, help="组播地址")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help="组播端口")
    parser.add_argument(
        "--iface-ip",
        default="0.0.0.0",
        help="加入组播时使用的本地接口 IP，默认 0.0.0.0",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=-1.0,
        help="接收超时时间（秒），默认 -1 表示无限监听",
    )
    parser.add_argument(
        "--count",
        type=int,
        default=-1,
        help="期望接收的报文数量，默认 -1 表示持续监听不自动退出",
    )
    return parser.parse_args()


def discover_iface_ips() -> List[str]:
    try:
        result = subprocess.run(
            ["ip", "-o", "-4", "addr", "show", "up"],
            check=True,
            capture_output=True,
            text=True,
        )
    except Exception:  # noqa: BLE001
        return []

    iface_ips: List[str] = []
    for line in result.stdout.splitlines():
        parts = line.split()
        if len(parts) < 4:
            continue
        iface_name = parts[1]
        if iface_name == "lo":
            continue
        ip_with_mask = parts[3]
        ip = ip_with_mask.split("/", 1)[0]
        if ip not in iface_ips:
            iface_ips.append(ip)
    return iface_ips


def build_socket(group: str, port: int, iface_ip: str) -> Tuple[socket.socket, str, List[str]]:
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    bind_desc = f"{group}:{port}"
    try:
        sock.bind((group, port))
    except OSError:
        sock.bind(("", port))
        bind_desc = f"0.0.0.0:{port}"

    iface_ips = [iface_ip]
    if iface_ip == "0.0.0.0":
        iface_ips = discover_iface_ips()
        if not iface_ips:
            iface_ips = ["0.0.0.0"]

    joined_iface_ips: List[str] = []
    for current_iface_ip in iface_ips:
        mreq = struct.pack(
            "4s4s",
            socket.inet_aton(group),
            socket.inet_aton(current_iface_ip),
        )
        sock.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP, mreq)
        joined_iface_ips.append(current_iface_ip)

    sock.settimeout(0.5)
    return sock, bind_desc, joined_iface_ips


def resolve_logical_msg_id(message: Dict[str, Any]) -> int:
    msg_id = int(message.get("msg_id", -1))
    if msg_id == MSG_ID_CMD:
        return int(message.get("cmd_id", -1))
    return msg_id


def validate_message(message: Dict[str, Any]) -> Tuple[bool, str]:
    missing = [
        field
        for field in (
            "msg_id",
            "msg_sn",
            "msg_type",
            "tx_sys_id",
            "rx_sys_id",
            "yr",
            "mo",
            "dy",
            "h",
            "min",
            "sec",
            "msec",
        )
        if field not in message
    ]
    if missing:
        return False, f"缺少公共字段: {', '.join(missing)}"

    logical_msg_id = resolve_logical_msg_id(message)
    if logical_msg_id == MSG_ID_EO_SERVO:
        required = ("dev_id", "ctrl_en", "mode_h", "mode_v", "loc_h", "loc_v")
    elif logical_msg_id == MSG_ID_EO_PT:
        required = ("pt_dev_en", "pt_ctrl_en", "pt_focal", "pt_focus")
    elif logical_msg_id == MSG_ID_IR:
        required = ("ir_dev_en", "ir_ctrl_en", "ir_focal", "ir_focus")
    else:
        return False, f"未知控制报文: msg_id=0x{int(message.get('msg_id', -1)):04X}"

    missing = [field for field in required if field not in message]
    if missing:
        return False, f"业务字段缺失: {', '.join(missing)}"

    return True, f"通过校验 logical_msg_id=0x{logical_msg_id:04X}"


def parse_common_header(message: Dict[str, Any], logical_msg_id: int) -> Dict[str, Any]:
    return {
        "物理报文ID": f"0x{int(message.get('msg_id', -1)):04X}",
        "逻辑报文ID": f"0x{logical_msg_id:04X}",
        "报文序号": message.get("msg_sn"),
        "报文类型": message.get("msg_type"),
        "发送方": {
            "sys_id": message.get("tx_sys_id"),
            "dev_type": message.get("tx_dev_type"),
            "dev_id": message.get("tx_dev_id"),
            "subdev_id": message.get("tx_subdev_id"),
        },
        "接收方": {
            "sys_id": message.get("rx_sys_id"),
            "dev_type": message.get("rx_dev_type"),
            "dev_id": message.get("rx_dev_id"),
            "subdev_id": message.get("rx_subdev_id"),
        },
        "时间戳": (
            f"{message.get('yr')}-{int(message.get('mo', 0)):02d}-{int(message.get('dy', 0)):02d} "
            f"{int(message.get('h', 0)):02d}:{int(message.get('min', 0)):02d}:"
            f"{int(message.get('sec', 0)):02d}.{message.get('msec')}"
        ),
        "信息类型": message.get("cont_type"),
        "信息数量": message.get("cont_sum"),
    }


def parse_servo_control(message: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "类型": "光电伺服控制",
        "设备选择": message.get("dev_id"),
        "上电": message.get("dev_en"),
        "控制使能": message.get("ctrl_en"),
        "水平模式": message.get("mode_h"),
        "垂直模式": message.get("mode_v"),
        "水平速度使能": message.get("speed_en_h"),
        "水平速度": message.get("speed_h"),
        "垂直速度使能": message.get("speed_en_v"),
        "垂直速度": message.get("speed_v"),
        "水平位置使能": message.get("loc_en_h"),
        "水平位置": message.get("loc_h"),
        "垂直位置使能": message.get("loc_en_v"),
        "垂直位置": message.get("loc_v"),
        "脱靶量使能": message.get("offset_en"),
        "水平脱靶量": message.get("offset_h"),
        "垂直脱靶量": message.get("offset_v"),
    }


def parse_visible_light_control(message: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "类型": "可见光控制",
        "设备上电": message.get("pt_dev_en"),
        "控制使能": message.get("pt_ctrl_en"),
        "视场角使能": message.get("pt_fov_en"),
        "水平视场角": message.get("pt_fov_h"),
        "垂直视场角": message.get("pt_fov_v"),
        "焦距使能": message.get("pt_focal_en"),
        "焦距": message.get("pt_focal"),
        "聚焦使能": message.get("pt_focus_en"),
        "聚焦值": message.get("pt_focus"),
        "聚焦速度使能": message.get("pt_speed_en"),
        "聚焦速度": message.get("pt_focus_speed"),
        "亮度使能": message.get("pt_bri_en"),
        "亮度值": message.get("pt_bri_ctrs"),
        "对比度使能": message.get("pt_ctrs_en"),
        "对比度值": message.get("pt_ctrs"),
        "透雾使能": message.get("pt_ofr_en"),
        "透雾值": message.get("pt_ofr"),
        "聚焦模式": message.get("pt_focus_mode"),
        "自动变倍": message.get("pt_zoom"),
    }


def parse_infrared_control(message: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "类型": "红外控制",
        "设备上电": message.get("ir_dev_en"),
        "控制使能": message.get("ir_ctrl_en"),
        "视场角使能": message.get("ir_fov_en"),
        "水平视场角": message.get("ir_fov_h"),
        "垂直视场角": message.get("ir_fov_v"),
        "焦距使能": message.get("ir_focal_en"),
        "焦距": message.get("ir_focal"),
        "聚焦使能": message.get("ir_focus_en"),
        "聚焦值": message.get("ir_focus"),
        "聚焦速度使能": message.get("ir_speed_en"),
        "聚焦速度": message.get("ir_focus_speed"),
        "亮度使能": message.get("ir_bri_en"),
        "亮度值": message.get("ir_bri_ctrs"),
        "对比度使能": message.get("ir_ctrs_en"),
        "对比度值": message.get("ir_ctrs"),
        "聚焦模式": message.get("ir_focus_mode"),
        "自动变倍": message.get("ir_zoom"),
    }


def parse_message(message: Dict[str, Any]) -> Dict[str, Any]:
    logical_msg_id = resolve_logical_msg_id(message)
    parsed: Dict[str, Any] = {
        "公共头": parse_common_header(message, logical_msg_id),
    }

    if logical_msg_id == MSG_ID_EO_SERVO:
        parsed["业务内容"] = parse_servo_control(message)
    elif logical_msg_id == MSG_ID_EO_PT:
        parsed["业务内容"] = parse_visible_light_control(message)
    elif logical_msg_id == MSG_ID_IR:
        parsed["业务内容"] = parse_infrared_control(message)
    else:
        parsed["业务内容"] = {"类型": "未知", "logical_msg_id": logical_msg_id}

    return parsed


def deadline_reached(deadline: Optional[float]) -> bool:
    if deadline is None:
        return False
    return time.time() >= deadline


def main() -> int:
    args = parse_args()
    sock, bind_desc, joined_iface_ips = build_socket(args.group, args.port, args.iface_ip)
    deadline = None if args.timeout < 0 else time.time() + args.timeout
    received = 0
    count_limited = args.count >= 0

    timeout_text = "无限" if args.timeout < 0 else f"{args.timeout}s"
    print(f"监听测试组播 {args.group}:{args.port}，超时 {timeout_text}")
    print(f"本地绑定: {bind_desc}")
    print(f"加入组播接口IP: {', '.join(joined_iface_ips)}")
    if args.iface_ip == "0.0.0.0" and len(joined_iface_ips) > 1:
        print(
            "[WARN] 当前是多网卡环境。本机组播回环测试时，建议显式指定 "
            "--iface-ip 为发送网卡 IP，例如 192.168.1.112。"
        )
    print("按 Ctrl+C 退出")

    try:
        while not deadline_reached(deadline) and (
            not count_limited or received < args.count
        ):
            try:
                data, addr = sock.recvfrom(65535)
            except socket.timeout:
                continue

            try:
                message = json.loads(data.decode("utf-8"))
            except Exception as exc:  # noqa: BLE001
                print(f"[ERROR] JSON 解析失败 {addr}: {exc}")
                continue

            ok, detail = validate_message(message)
            logical_msg_id = resolve_logical_msg_id(message)
            parsed = parse_message(message)
            print("-" * 80)
            print(f"来源: {addr}")
            print(f"msg_id: 0x{int(message.get('msg_id', -1)):04X}")
            if int(message.get("msg_id", -1)) == MSG_ID_CMD:
                print(f"cmd_id: 0x{int(message.get('cmd_id', -1)):04X}")
            print(f"logical_msg_id: 0x{logical_msg_id:04X}")
            print(f"校验结果: {'PASS' if ok else 'FAIL'} {detail}")
            print("解析结果:")
            print(json.dumps(parsed, ensure_ascii=False, indent=2))
            print("原始报文:")
            print(json.dumps(message, ensure_ascii=False, indent=2))
            if ok:
                received += 1
    except KeyboardInterrupt:
        print("\n收到中断，退出监听")
    finally:
        sock.close()

    if count_limited and deadline is not None and received < args.count:
        print(f"[FAIL] 仅收到 {received}/{args.count} 条有效控制报文")
        return 1

    if count_limited:
        print(f"[PASS] 收到 {received}/{args.count} 条有效控制报文")
    else:
        print(f"[PASS] 本次共收到 {received} 条有效控制报文")
    return 0


if __name__ == "__main__":
    sys.exit(main())
