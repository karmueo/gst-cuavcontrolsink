# Scripts

这个目录用于存放 `gst-cuavcontrolsink` 相关的测试、联调、仿真脚本。

当前包含：

- `test_cuav_control_receiver.py`：接收并校验 `deepstream-app` 发送的 C-UAV 控制测试报文
- `start_test_cuav_control_receiver.sh`：启动测试组播接收脚本
- `run_real_device_single_item_test.sh`：基于主配置生成临时真实设备测试配置，并启动 `deepstream-app`
- `analyze_real_device_test_log.py`：解析真实设备单项测试日志，汇总哪些控制有效
