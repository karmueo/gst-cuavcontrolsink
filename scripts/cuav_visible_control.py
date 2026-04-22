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
    try:
        pass
    finally:
        send_sock.close()
        recv_sock.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())