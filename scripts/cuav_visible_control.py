#!/usr/bin/env python3
"""
C-UAV 可见光控制测试工具
通过键盘方向键控制可见光焦距
"""

import argparse
import json
import socket
import struct
import sys
import time
from typing import Tuple

# 默认组播地址
DEFAULT_SEND_GROUP = "230.1.88.51"
DEFAULT_SEND_PORT = 8003
DEFAULT_RECV_GROUP = "230.1.88.51"
DEFAULT_RECV_PORT = 8013

MSG_ID_VISIBLE_CONTROL = 0x7205  # 28989

msg_sn = 0


def get_current_time() -> dict:
    """获取当前时间戳字典"""
    now = time.localtime()
    ms = int((time.time() % 1) * 1000)
    return {
        "yr": now.tm_year,
        "mo": now.tm_mon,
        "dy": now.tm_mday,
        "h": now.tm_hour,
        "min": now.tm_min,
        "sec": now.tm_sec,
        "msec": ms,
    }


def build_visible_control_msg(pt_focal_en: int) -> dict:
    """构建可见光控制报文"""
    global msg_sn
    msg_sn += 1
    time_fields = get_current_time()
    return {
        "msg_id": MSG_ID_VISIBLE_CONTROL,
        "msg_sn": msg_sn,
        "msg_type": 0,
        "tx_sys_id": 5,
        "tx_dev_type": 5,
        "tx_dev_id": 1,
        "tx_subdev_id": 999,
        "rx_sys_id": 999,
        "rx_dev_type": 999,
        "rx_dev_id": 999,
        "rx_subdev_id": 999,
        **time_fields,
        "cont_type": 0,
        "cont_sum": 1,
        "pt_dev_en": 1,
        "pt_ctrl_en": 1,
        "pt_fov_en": 0,
        "pt_fov_h": 0,
        "pt_fov_v": 0,
        "pt_focal_en": pt_focal_en,
        "pt_focal": 0,
        "pt_focus_en": 0,
        "pt_focus": 0,
        "pt_speed_en": 0,
        "pt_focus_speed": 0,
        "pt_bri_en": 0,
        "pt_bri_ctrs": 0,
        "pt_ctrs_en": 0,
        "pt_ctrs": 0,
        "pt_ofr_en": 0,
        "pt_ofr": 0,
        "pt_focus_mode": 0,
        "pt_zoom": 0,
    }


def send_command(sock: socket.socket, target: Tuple[str, int], pt_focal_en: int) -> None:
    """发送控制命令"""
    msg = build_visible_control_msg(pt_focal_en)
    data = json.dumps(msg, ensure_ascii=False).encode("utf-8")
    sock.sendto(data, target)
    print(f"[发送] {json.dumps(msg, ensure_ascii=False)}")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="C-UAV 可见光控制测试工具")
    parser.add_argument("--send-ip", default=DEFAULT_SEND_GROUP, help="发送目标组播地址")
    parser.add_argument("--send-port", type=int, default=DEFAULT_SEND_PORT, help="发送目标端口")
    parser.add_argument("--recv-ip", default=DEFAULT_RECV_GROUP, help="接收组播地址")
    parser.add_argument("--recv-port", type=int, default=DEFAULT_RECV_PORT, help="接收端口")
    return parser.parse_args()


def create_send_socket(group: str, port: int) -> socket.socket:
    """创建发送socket，加入组播"""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        sock.bind((group, port))
    except OSError:
        sock.bind(("", port))
    mreq = struct.pack("4s4s", socket.inet_aton(group), socket.inet_aton("0.0.0.0"))
    sock.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP, mreq)
    sock.settimeout(0.1)
    return sock


def create_recv_socket(group: str, port: int) -> socket.socket:
    """创建接收socket，加入组播"""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        sock.bind((group, port))
    except OSError:
        sock.bind(("", port))
    mreq = struct.pack("4s4s", socket.inet_aton(group), socket.inet_aton("0.0.0.0"))
    sock.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP, mreq)
    sock.settimeout(0.1)
    return sock


def main() -> int:
    args = parse_args()
    print(f"发送 -> {args.send_ip}:{args.send_port}")
    print(f"接收 <- {args.recv_ip}:{args.recv_port}")
    send_sock = create_send_socket(args.send_ip, args.send_port)
    recv_sock = create_recv_socket(args.recv_ip, args.recv_port)
    print("Socket 初始化完成")
    print("按 ↑/↓ 调整焦距，按 Q 退出")
    send_addr = (args.send_ip, args.send_port)

    try:
        while True:
            # 尝试接收反馈
            try:
                data, addr = recv_sock.recvfrom(65535)
                recv_msg = json.loads(data.decode("utf-8"))
                print(f"[接收] {addr} <- {json.dumps(recv_msg, ensure_ascii=False)}")
            except socket.timeout:
                pass
    except KeyboardInterrupt:
        pass
    finally:
        send_sock.close()
        recv_sock.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())