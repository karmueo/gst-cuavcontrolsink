#!/usr/bin/env python3
"""
C-UAV 可见光控制测试工具
通过键盘方向键控制可见光焦距
"""

import os
import sys

# 禁用输出缓冲
sys.stdout = os.fdopen(sys.stdout.fileno(), 'w', buffering=1)  # 行缓冲
sys.stderr = os.fdopen(sys.stderr.fileno(), 'w', buffering=1)  # 行缓冲

import argparse
import json
import socket
import struct
import termios
import time
import tty
from typing import Tuple, List

# 默认组播地址
DEFAULT_SEND_GROUP = "230.1.88.51"
DEFAULT_SEND_PORT = 8003
DEFAULT_RECV_GROUP = "230.1.88.51"
DEFAULT_RECV_PORT = 8013

MSG_ID_VISIBLE_CONTROL = 0x7205  # 29189
MSG_ID_EO_PARAMS = 0x7201  # 29185 - 光电系统参数

msg_sn = 0
awaiting_response = False  # 是否等待焦距变化响应


# 光电系统参数字段中文注释
EO_PARAMS_FIELD_NAMES = {
    "msg_id": "报文ID",
    "msg_sn": "报文序号",
    "msg_type": "报文类型",
    "tx_sys_id": "发送方系统号",
    "tx_dev_type": "发送方设备类型",
    "tx_dev_id": "发送方设备编号",
    "tx_subdev_id": "发送方分系统编号",
    "rx_sys_id": "接收方系统号",
    "rx_dev_type": "接收方设备类型",
    "rx_dev_id": "接收方设备编号",
    "rx_subdev_id": "接收方分系统编号",
    "yr": "年",
    "mo": "月",
    "dy": "日",
    "h": "时",
    "min": "分",
    "sec": "秒",
    "msec": "毫秒",
    "cont_type": "信息类型",
    "cont_sum": "信息数量",
    "cmd_id": "指令ID",
    "cmd_coef1": "指令系数1",
    "sv_stat": "伺服状态",
    "sv_err": "伺服错误代码",
    "st_mode_h": "伺服水平模式",
    "st_mode_v": "伺服垂直模式",
    "st_loc_h": "伺服水平指向(度)",
    "st_loc_v": "伺服垂直指向(度)",
    "pt_stat": "可见光状态",
    "pt_err": "可见光错误代码",
    "pt_focal": "可见光焦距",
    "pt_focus": "可见光聚焦",
    "pt_fov_h": "可见光水平视场",
    "pt_fov_v": "可见光垂直视场",
    "ir_stat": "红外状态",
    "ir_err": "红外错误代码",
    "ir_focal": "红外焦距",
    "ir_focus": "红外聚焦",
    "ir_fov_h": "红外水平视场",
    "ir_fov_v": "红外垂直视场",
    "dm_stat": "测距状态",
    "dm_err": "测距错误代码",
    "dm_dev": "测距设备",
    "trk_dev": "跟踪设备",
    "trk_mod": "跟踪模式",
    "det_trk": "检测跟踪",
    "trk_stat": "目标状态",
    "pt_zoom": "可见光自动变倍",
    "ir_zoom": "红外自动变倍",
    "trk_str": "跟踪开关",
    "pt_focus_mode": "可见光聚焦模式",
    "ir_focus_mode": "红外聚焦模式",
    "ir_trk_link": "红外联动",
    "pt_trk_link": "光电联动",
}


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
        "tx_sys_id": 0,
        "tx_dev_type": 0,
        "tx_dev_id": 0,
        "tx_subdev_id": 0,
        "rx_sys_id": 0,
        "rx_dev_type": 1,
        "rx_dev_id": 1,
        "rx_subdev_id": 0,
        **time_fields,
        "cont_type": 0,
        "cont_sum": 1,
        "cmd_id": 1,
        "cmd_coef1": 3,
        "pt_dev_en": 1,
        "pt_ctrl_en": 1,
        "pt_fov_en": 0,
        "pt_fov_h": 0,
        "pt_fov_v": 0,
        "pt_focal_en": pt_focal_en,
        "pt_focal": 8,
        "pt_focus_en": 0,
        "pt_focus": 100,
        "pt_speed_en": 0,
        "pt_focus_speed": 0,
        "pt_bri_en": 0,
        "pt_bri_ctrs": 0,
        "pt_ctrs_en": 0,
        "pt_ctrs": 0,
        "pt_ofr_en": 2,
        "pt_ofr": 0,
        "pt_focus_mode": 2,
        "pt_zoom": 0,
    }


def send_command(sock: socket.socket, target: Tuple[str, int], pt_focal_en: int) -> None:
    """发送可见光控制命令"""
    global awaiting_response
    msg = build_visible_control_msg(pt_focal_en)
    data = json.dumps(msg, ensure_ascii=False).encode("utf-8")
    sock.sendto(data, target)
    awaiting_response = True
    labels = {3: "焦距增加", 4: "焦距减小", 0: "焦距停止"}
    print(f"\n[发送] {labels.get(pt_focal_en, '?')} (pt_focal_en={pt_focal_en})")
    for key, value in msg.items():
        comment = EO_PARAMS_FIELD_NAMES.get(key, key)
        print(f"  {key}: {value}  # {comment}")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="C-UAV 可见光控制测试工具")
    parser.add_argument("--send-ip", default=DEFAULT_SEND_GROUP, help="发送目标组播地址")
    parser.add_argument("--send-port", type=int, default=DEFAULT_SEND_PORT, help="发送目标端口")
    parser.add_argument("--recv-ip", default=DEFAULT_RECV_GROUP, help="接收组播地址")
    parser.add_argument("--recv-port", type=int, default=DEFAULT_RECV_PORT, help="接收端口")
    parser.add_argument("--iface", default="eno1", help="网卡名称，用于接收组播")
    parser.add_argument("--debug", action="store_true", help="开启调试模式，打印所有接收的 0x7201 报文")
    return parser.parse_args()


def setup_terminal() -> list:
    """配置终端为原始模式（保留 OPOST 确保 \\n 正常换行）"""
    fd = sys.stdin.fileno()
    old_settings = termios.tcgetattr(fd)
    new_settings = termios.tcgetattr(fd)
    # 输入：原始模式（禁用 ICANON, ECHO, ISIG 等）
    new_settings[3] &= ~(termios.ICANON | termios.ECHO | termios.ECHOE
                          | termios.ISIG | termios.IEXTEN)
    # 输入：无最小读取字节数，无超时
    new_settings[6][termios.VMIN] = 0
    new_settings[6][termios.VTIME] = 0
    termios.tcsetattr(fd, termios.TCSAFLUSH, new_settings)
    return old_settings


def restore_terminal(old_settings: list) -> None:
    """恢复终端设置"""
    fd = sys.stdin.fileno()
    termios.tcsetattr(fd, termios.TCSADRAIN, old_settings)


def read_key() -> str:
    """读取单个按键，返回按键序列"""
    fd = sys.stdin.fileno()
    return sys.stdin.read(1)


def create_send_socket(group: str, port: int, iface_ip: str = "0.0.0.0") -> socket.socket:
    """创建发送socket，加入组播"""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        sock.bind(("", port))
    except OSError:
        sock.bind(("", 0))
    # 发送端必须显式指定组播出口网卡，否则内核可能从默认路由发出，导致抓包接口不匹配。
    if iface_ip and iface_ip != "0.0.0.0":
        sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF, socket.inet_aton(iface_ip))
    sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 1)
    sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_LOOP, 1)
    sock.settimeout(0.1)
    return sock


def get_interface_ip(iface_name: str) -> str:
    """获取指定网卡的 IP 地址"""
    import subprocess
    try:
        result = subprocess.run(
            ["ip", "-o", "-4", "addr", "show", iface_name],
            check=True,
            capture_output=True,
            text=True,
        )
        for line in result.stdout.splitlines():
            parts = line.split()
            if len(parts) >= 4:
                ip_with_mask = parts[3]
                return ip_with_mask.split("/")[0]
    except Exception:
        pass
    return "0.0.0.0"


def create_recv_socket(group: str, port: int, iface_ip: str = "0.0.0.0") -> socket.socket:
    """创建接收socket，加入组播"""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        sock.bind((group, port))
    except OSError:
        sock.bind(("", port))
    mreq = struct.pack("4s4s", socket.inet_aton(group), socket.inet_aton(iface_ip))
    sock.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP, mreq)
    sock.settimeout(0.1)
    return sock


def print_recv(msg: dict, addr: tuple) -> None:
    """打印接收的报文，一行一个字段"""
    print(f"[接收] {addr}")
    for key, value in msg.items():
        comment = EO_PARAMS_FIELD_NAMES.get(key, key)
        print(f"  {key}: {value}  # {comment}")


def main() -> int:
    global awaiting_response

    print("=== C-UAV 可见光控制测试工具 ===")
    args = parse_args()
    iface_ip = get_interface_ip(args.iface)
    print(f"发送 -> {args.send_ip}:{args.send_port}")
    print(f"接收 <- {args.recv_ip}:{args.recv_port} (iface: {args.iface}={iface_ip})")
    send_sock = create_send_socket(args.send_ip, args.send_port, iface_ip)
    recv_sock = create_recv_socket(args.recv_ip, args.recv_port, iface_ip)
    debug_mode = args.debug
    old_terminal_settings = setup_terminal()
    print("Socket 初始化完成")
    print("按 ↑ 增加焦距，按 ↓ 减小焦距，按 空格 停止，按 Q 退出")

    send_addr = (args.send_ip, args.send_port)

    try:
        while True:
            # 尝试接收反馈
            try:
                data, addr = recv_sock.recvfrom(65535)
                recv_msg = json.loads(data.decode("utf-8"))
                msg_id = int(recv_msg.get("msg_id", 0))
                if msg_id == MSG_ID_EO_PARAMS:
                    if awaiting_response:
                        print_recv(recv_msg, addr)
                        awaiting_response = False
                    elif debug_mode:
                        print(f"[调试] pt_focal={recv_msg.get('pt_focal')}  pt_focus={recv_msg.get('pt_focus')}")
            except socket.timeout:
                pass

            # 检查键盘输入（非阻塞）
            import select
            if select.select([sys.stdin], [], [], 0)[0]:
                key = read_key()
                if key == 'q' or key == 'Q':
                    print("\n收到退出指令")
                    break
                elif key == ' ':  # 空格 → 停止
                    send_command(send_sock, send_addr, 0)
                elif key == '\x1b':  # ESC 开始方向键序列
                    key2 = read_key()
                    if key2 == '[':
                        key3 = read_key()
                        if key3 == 'A':  # UP → 增加焦距
                            send_command(send_sock, send_addr, 3)
                        elif key3 == 'B':  # DOWN → 减小焦距
                            send_command(send_sock, send_addr, 4)
    except KeyboardInterrupt:
        pass
    finally:
        restore_terminal(old_terminal_settings)
        send_sock.close()
        recv_sock.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
