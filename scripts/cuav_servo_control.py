#!/usr/bin/env python3
"""
C-UAV 伺服控制测试工具
通过键盘方向键控制伺服水平/垂直转动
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
from typing import Optional, Tuple

# 默认组播地址
DEFAULT_SEND_GROUP = "230.1.88.51"
DEFAULT_SEND_PORT = 8003
DEFAULT_RECV_GROUP = "230.1.88.51"
DEFAULT_RECV_PORT = 8013

MSG_ID_SERVO_CONTROL = 0x7204  # 29188
MSG_ID_EO_PARAMS = 0x7201  # 29185 - 光电系统参数

msg_sn = 0
awaiting_response = False
current_speed_h = 5
current_speed_v = 5
current_loc_h = 180.0
current_loc_v = 10.0
servo_step_deg = 5.0

SPEED_MIN = 1
SPEED_MAX = 200
SPEED_STEP = 5
LOC_H_MIN = 0.0
LOC_H_MAX = 360.0
LOC_V_MIN = -90.0
LOC_V_MAX = 90.0

# 伺服位置控制字段中文注释
SERVO_FIELD_NAMES = {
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
    "dev_id": "设备类型",
    "dev_en": "设备使能",
    "ctrl_en": "控制使能",
    "mode_h": "水平控制模式",
    "mode_v": "垂直控制模式",
    "speed_en_h": "水平速度使能",
    "speed_h": "水平速度",
    "speed_en_v": "垂直速度使能",
    "speed_v": "垂直速度",
    "loc_en_h": "水平位置使能",
    "loc_h": "水平位置(度)",
    "loc_en_v": "垂直位置使能",
    "loc_v": "垂直位置(度)",
    "offset_en": "脱靶量使能",
    "offset_h": "水平脱靶量",
    "offset_v": "垂直脱靶量",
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


def clamp_speed(value: int) -> int:
    return max(SPEED_MIN, min(SPEED_MAX, value))


def clamp_loc_h(value: float) -> float:
    return min(LOC_H_MAX, max(LOC_H_MIN, value % 360.0))


def clamp_loc_v(value: float) -> float:
    return max(LOC_V_MIN, min(LOC_V_MAX, value))


def build_servo_control_msg(loc_en_h: int, loc_en_v: int, loc_h: float, loc_v: float) -> dict:
    """构建伺服控制报文

    Args:
        loc_en_h: 水平位置使能 (0=无效 3=增加/右转 4=减小/左转)
        loc_en_v: 垂直位置使能 (0=无效 3=增加/上转 4=减小/下转)
    """
    global msg_sn
    msg_sn += 1
    time_fields = get_current_time()
    return {
        "msg_id": MSG_ID_SERVO_CONTROL,
        "msg_sn": msg_sn,
        "msg_type": 0,
        "tx_sys_id": 999,
        "tx_dev_type": 1,
        "tx_dev_id": 999,
        "tx_subdev_id": 999,
        "rx_sys_id": 999,
        "rx_dev_type": 1,
        "rx_dev_id": 999,
        "rx_subdev_id": 999,
        **time_fields,
        "cont_type": 0,
        "cont_sum": 1,
        "cmd_id": 1,
        "cmd_coef1": 2,
        "dev_id": 0,
        "dev_en": 1,
        "ctrl_en": 1,
        "mode_h": 0,
        "mode_v": 0,
        "speed_en_h": 1,
        "speed_h": current_speed_h,
        "speed_en_v": 1,
        "speed_v": current_speed_v,
        "loc_en_h": loc_en_h,
        "loc_h": loc_h,
        "loc_en_v": loc_en_v,
        "loc_v": loc_v,
        "offset_en": 0,
        "offset_h": 0,
        "offset_v": 0,
    }


def send_command(
    sock: socket.socket,
    target: Tuple[str, int],
    loc_en_h: int,
    loc_en_v: int,
    loc_h: float,
    loc_v: float,
    action_name: Optional[str] = None,
) -> None:
    """发送伺服控制命令"""
    global awaiting_response
    msg = build_servo_control_msg(loc_en_h, loc_en_v, loc_h, loc_v)
    data = json.dumps(msg, ensure_ascii=False).encode("utf-8")
    sock.sendto(data, target)
    awaiting_response = True
    labels_h = {0: "停止", 1: "设置", 3: "右转", 4: "左转"}
    labels_v = {0: "停止", 1: "设置", 3: "上转", 4: "下转"}
    if action_name is None:
        action_name = f"水平={labels_h.get(loc_en_h, '?')} 垂直={labels_v.get(loc_en_v, '?')}"
    print(f"\n[发送] {action_name}")
    print(f"  当前速度: H={current_speed_h} V={current_speed_v}")
    print(f"  当前目标: H={loc_h:.2f} V={loc_v:.2f}")
    for key, value in msg.items():
        comment = SERVO_FIELD_NAMES.get(key, key)
        print(f"  {key}: {value}  # {comment}")


def adjust_speed(delta_h: int = 0, delta_v: int = 0) -> None:
    """调整当前伺服速度并保持在协议范围内"""
    global current_speed_h, current_speed_v
    current_speed_h = clamp_speed(current_speed_h + delta_h)
    current_speed_v = clamp_speed(current_speed_v + delta_v)


def send_speed_command(sock: socket.socket, target: Tuple[str, int], delta_h: int = 0, delta_v: int = 0) -> None:
    """发送仅更新速度的伺服控制命令"""
    adjust_speed(delta_h, delta_v)
    direction = "降低" if delta_h < 0 or delta_v < 0 else "提高"
    send_command(
        sock,
        target,
        1,
        1,
        current_loc_h,
        current_loc_v,
        action_name=f"速度{direction} H={current_speed_h} V={current_speed_v}",
    )


def send_move_command(sock: socket.socket, target: Tuple[str, int], delta_h: float = 0.0, delta_v: float = 0.0) -> None:
    """按固定步进更新目标角度并发送伺服控制命令"""
    global current_loc_h, current_loc_v
    current_loc_h = clamp_loc_h(current_loc_h + delta_h)
    current_loc_v = clamp_loc_v(current_loc_v + delta_v)

    action_name = f"位置设置 H={current_loc_h:.2f} V={current_loc_v:.2f} step={servo_step_deg:.2f}deg"
    send_command(
        sock,
        target,
        1,
        1,
        current_loc_h,
        current_loc_v,
        action_name=action_name,
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="C-UAV 伺服控制测试工具")
    parser.add_argument("--send-ip", default=DEFAULT_SEND_GROUP, help="发送目标组播地址")
    parser.add_argument("--send-port", type=int, default=DEFAULT_SEND_PORT, help="发送目标端口")
    parser.add_argument("--recv-ip", default=DEFAULT_RECV_GROUP, help="接收组播地址")
    parser.add_argument("--recv-port", type=int, default=DEFAULT_RECV_PORT, help="接收端口")
    parser.add_argument("--iface", default="eno1", help="网卡名称，用于接收组播")
    parser.add_argument("--step-deg", type=float, default=5.0, help="每次按方向键转动的固定角度，单位度")
    parser.add_argument("--speed", type=int, default=5, help="伺服控制速度，范围 1-200")
    parser.add_argument("--start-loc-h", type=float, default=None, help="启动时自动定位的水平角度；不设置则不自动转动")
    parser.add_argument("--start-loc-v", type=float, default=None, help="启动时自动定位的垂直角度；不设置则不自动转动")
    parser.add_argument("--debug", action="store_true", help="开启调试模式，打印所有接收的 0x7201 报文")
    return parser.parse_args()


def setup_terminal() -> list:
    """配置终端为原始模式（保留 OPOST 确保 \\n 正常换行）"""
    fd = sys.stdin.fileno()
    old_settings = termios.tcgetattr(fd)
    new_settings = termios.tcgetattr(fd)
    new_settings[3] &= ~(termios.ICANON | termios.ECHO | termios.ECHOE
                          | termios.ISIG | termios.IEXTEN)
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
    """打印接收的报文"""
    print(f"[接收] {addr}")
    for key, value in msg.items():
        comment = SERVO_FIELD_NAMES.get(key, key)
        print(f"  {key}: {value}  # {comment}")


def main() -> int:
    global awaiting_response, current_speed_h, current_speed_v, current_loc_h, current_loc_v, servo_step_deg

    print("=== C-UAV 伺服控制测试工具 ===")
    args = parse_args()
    servo_step_deg = max(0.1, args.step_deg)
    current_speed_h = clamp_speed(args.speed)
    current_speed_v = clamp_speed(args.speed)
    start_loc_h_set = args.start_loc_h is not None
    start_loc_v_set = args.start_loc_v is not None
    if start_loc_h_set:
        current_loc_h = clamp_loc_h(args.start_loc_h)
    if start_loc_v_set:
        current_loc_v = clamp_loc_v(args.start_loc_v)
    iface_ip = get_interface_ip(args.iface)
    print(f"发送 -> {args.send_ip}:{args.send_port}")
    print(f"接收 <- {args.recv_ip}:{args.recv_port} (iface: {args.iface}={iface_ip})")
    print(f"固定步进: {servo_step_deg:.2f} 度")
    print(f"固定速度: H={current_speed_h} V={current_speed_v}")
    if start_loc_h_set or start_loc_v_set:
        print(f"启动自动定位: H={current_loc_h:.2f} V={current_loc_v:.2f}")
    else:
        print("启动时不自动定位")
    send_sock = create_send_socket(args.send_ip, args.send_port, iface_ip)
    recv_sock = create_recv_socket(args.recv_ip, args.recv_port, iface_ip)
    debug_mode = args.debug
    old_terminal_settings = setup_terminal()
    print("Socket 初始化完成")
    print("按 ←/→ 控制水平转动，按 ↑/↓ 控制垂直转动，按 [ 降低速度，按 ] 提高速度，按 空格 停止，按 Q 退出")

    send_addr = (args.send_ip, args.send_port)

    if start_loc_h_set or start_loc_v_set:
        send_command(
            send_sock,
            send_addr,
            1,
            1,
            current_loc_h,
            current_loc_v,
            action_name="启动自动定位",
        )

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
                        st_loc_h = recv_msg.get("st_loc_h")
                        st_loc_v = recv_msg.get("st_loc_v")
                        print(f"[调试] st_loc_h={st_loc_h}  st_loc_v={st_loc_v}")
            except socket.timeout:
                pass

            # 检查键盘输入（非阻塞）
            import select
            if select.select([sys.stdin], [], [], 0)[0]:
                key = read_key()
                if key == 'q' or key == 'Q':
                    print("\n收到退出指令")
                    break
                elif key == ' ':  # 空格 → 全部停止
                    send_command(send_sock, send_addr, 0, 0, current_loc_h, current_loc_v, action_name="停止")
                elif key == '[':  # 降低速度
                    send_speed_command(send_sock, send_addr, -SPEED_STEP, -SPEED_STEP)
                elif key == ']':  # 提高速度
                    send_speed_command(send_sock, send_addr, SPEED_STEP, SPEED_STEP)
                elif key == '\x1b':  # ESC 开始方向键序列
                    key2 = read_key()
                    if key2 == '[':
                        key3 = read_key()
                        if key3 == 'A':  # UP → 垂直上转
                            send_move_command(send_sock, send_addr, 0.0, servo_step_deg)
                        elif key3 == 'B':  # DOWN → 垂直下转
                            send_move_command(send_sock, send_addr, 0.0, -servo_step_deg)
                        elif key3 == 'C':  # RIGHT → 水平右转
                            send_move_command(send_sock, send_addr, servo_step_deg, 0.0)
                        elif key3 == 'D':  # LEFT → 水平左转
                            send_move_command(send_sock, send_addr, -servo_step_deg, 0.0)
    except KeyboardInterrupt:
        pass
    finally:
        restore_terminal(old_terminal_settings)
        send_sock.close()
        recv_sock.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
