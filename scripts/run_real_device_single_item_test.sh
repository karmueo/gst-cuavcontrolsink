#!/usr/bin/env bash

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/../../.." && pwd)"
BASE_CONFIG="${BASE_CONFIG:-${REPO_ROOT}/src/deepstream-app/configs/yml/app_config.yml}"
TMP_CONFIG="${TMP_CONFIG:-/tmp/deepstream_app_real_device_test.yml}"
APP_BIN="${APP_BIN:-${REPO_ROOT}/build/deepstream-app}"
OUTPUT_LOG="${OUTPUT_LOG:-/tmp/deepstream_cuav_real_device_test.log}"
REAL_GROUP="${REAL_GROUP:-230.1.88.51}"
REAL_PORT="${REAL_PORT:-8003}"
REAL_IFACE="${REAL_IFACE:-eno1}"
REAL_TEST_ITEM="${REAL_TEST_ITEM:-visible_focal}"
VISIBLE_CONTROL_ENABLE="${VISIBLE_CONTROL_ENABLE:-1}"
INFRARED_CONTROL_ENABLE="${INFRARED_CONTROL_ENABLE:-0}"
SERVO_DEV_ID="${SERVO_DEV_ID:-2}"
GENERATE_ONLY="${GENERATE_ONLY:-0}"

if [[ ! -f "${BASE_CONFIG}" ]]; then
    echo "[ERROR] base config not found: ${BASE_CONFIG}" >&2
    exit 1
fi

if [[ ! -x "${APP_BIN}" ]]; then
    echo "[ERROR] deepstream-app not found or not executable: ${APP_BIN}" >&2
    exit 1
fi

echo "[RISK] 将使用真实设备测试配置驱动 ${REAL_GROUP}:${REAL_PORT}，可能真实转动云台并改变焦距。"
echo "[ROLLBACK] 停止进程，删除临时配置 ${TMP_CONFIG}，并恢复测试组播或关闭 sink type=8。"

python3 - "${BASE_CONFIG}" "${TMP_CONFIG}" "${REAL_GROUP}" "${REAL_PORT}" "${REAL_IFACE}" "${REAL_TEST_ITEM}" "${VISIBLE_CONTROL_ENABLE}" "${INFRARED_CONTROL_ENABLE}" "${SERVO_DEV_ID}" <<'PY'
import pathlib
import re
import sys

base_config = pathlib.Path(sys.argv[1])
tmp_config = pathlib.Path(sys.argv[2])
real_group = sys.argv[3]
real_port = sys.argv[4]
real_iface = sys.argv[5]
real_test_item = sys.argv[6]
visible_control_enable = sys.argv[7]
infrared_control_enable = sys.argv[8]
servo_dev_id = sys.argv[9]

def is_new_group(line: str) -> bool:
    return re.match(r"^[A-Za-z0-9_-]+:\s*$", line) is not None

text = base_config.read_text(encoding="utf-8")
lines = text.splitlines()
updated = []
in_sink5 = False
cuav_config_path = None
tmp_cuav_config = tmp_config.with_suffix(".cuav.yml")

replacements = {
    "multicast-ip": real_group,
    "port": real_port,
    "interface": real_iface,
    "visible-light-control-enable": visible_control_enable,
    "infrared-control-enable": infrared_control_enable,
    "servo-dev-id": servo_dev_id,
    "real-device-test-enable": "1",
    "real-device-test-zoom-only-enable": "1" if real_test_item in {"visible_focal", "infrared_focal"} else "0",
    "real-device-test-item": real_test_item,
    "simulate-target-enable": "1",
    "auto-track-enable": "1",
    "debug": "1",
}

for line in lines:
    if re.match(r"^sink5:\s*$", line):
        in_sink5 = True
        updated.append(line)
        continue

    if in_sink5 and is_new_group(line):
        in_sink5 = False

    if in_sink5:
        match = re.match(r"^(\s*)cuav-control-config-file\s*:\s*(.+?)\s*$", line)
        if match:
            raw_value = match.group(2).split("#", 1)[0].strip().strip("'\"")
            cuav_config_path = (base_config.parent / raw_value).resolve()
            updated.append(f"{match.group(1)}cuav-control-config-file: {tmp_cuav_config}")
            continue

        replaced = False
        for key, value in replacements.items():
            if re.match(rf"^\s{{2}}{re.escape(key)}\s*:", line):
                updated.append(f"  {key}: {value}")
                replaced = True
                break
        if replaced:
            continue

    updated.append(line)

if cuav_config_path is not None:
    if not cuav_config_path.is_file():
        raise SystemExit(f"[ERROR] cuav config not found: {cuav_config_path}")

    cuav_text = cuav_config_path.read_text(encoding="utf-8")
    cuav_lines = cuav_text.splitlines()
    cuav_updated = []
    in_cuav_group = False

    for line in cuav_lines:
        if re.match(r"^cuav-control:\s*$", line):
            in_cuav_group = True
            cuav_updated.append(line)
            continue

        if in_cuav_group and is_new_group(line):
            in_cuav_group = False

        if in_cuav_group:
            replaced = False
            for key, value in replacements.items():
                if re.match(rf"^\s{{2}}{re.escape(key)}\s*:", line):
                    cuav_updated.append(f"  {key}: {value}")
                    replaced = True
                    break
            if replaced:
                continue

        cuav_updated.append(line)

    tmp_cuav_config.write_text("\n".join(cuav_updated) + "\n", encoding="utf-8")

tmp_config.write_text("\n".join(updated) + "\n", encoding="utf-8")
print(f"[INFO] generated real-device config: {tmp_config}")
if cuav_config_path is not None:
    print(f"[INFO] generated real-device cuav config: {tmp_cuav_config}")
PY

echo "[INFO] 临时配置已生成: ${TMP_CONFIG}"
echo "[INFO] 真实设备目标: ${REAL_GROUP}:${REAL_PORT} iface=${REAL_IFACE} item=${REAL_TEST_ITEM} visible=${VISIBLE_CONTROL_ENABLE} infrared=${INFRARED_CONTROL_ENABLE} servo-dev-id=${SERVO_DEV_ID}"
echo "[INFO] 日志输出: ${OUTPUT_LOG}"

if [[ -d "${REPO_ROOT}/build-cuavcontrolsink" ]]; then
    export GST_PLUGIN_PATH="${REPO_ROOT}/build-cuavcontrolsink:${GST_PLUGIN_PATH:-}"
fi

if [[ "${GENERATE_ONLY}" == "1" ]]; then
    echo "[INFO] GENERATE_ONLY=1，仅生成临时配置，不启动 deepstream-app。"
    exit 0
fi

exec "${APP_BIN}" -c "${TMP_CONFIG}" 2>&1 | tee "${OUTPUT_LOG}"
