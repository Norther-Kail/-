# 树莓派多传感器数据采集与传输系统

## 项目概述

本项目实现树莓派的多传感器数据采集与局域网传输，包含以下功能模块：

| 模块 | 功能 | 数据保存 | 网络传输 |
|------|------|----------|----------|
| 摄像头 | 实时视频流 | 否 | UDP 5000 |
| WH-269 LED | 每2秒闪烁 | 否 | 无 |
| DHT11 | 温湿度(每秒) | 是(CSV) | UDP 5001 |
| Pixhawk | 飞控MAVLink数据 | 是(CSV) | UDP 5002 |
| 雷达 | 距离/扫描数据 | 是(CSV) | UDP 5003 |
| 心跳 | 系统状态 | 否 | UDP 5004 |

## 文件结构

```
/home/pi/multi_sensor_system/
├── main.py                  # 主程序入口
├── config.py                # 配置文件
├── requirements.txt         # Python依赖
├── sensor_system.service    # systemd服务文件
├── install_service.sh       # 一键安装脚本
├── README.md                # 本说明文档
├── modules/                 # 功能模块
│   ├── __init__.py
│   ├── camera_stream.py     # 摄像头视频流
│   ├── wh269_led.py         # WH-269 LED控制
│   ├── dht11_sensor.py      # DHT11温湿度
│   ├── pixhawk_reader.py    # Pixhawk飞控
│   ├── radar_reader.py      # 雷达数据
│   ├── data_manager.py      # 数据保存管理
│   └── network_sender.py    # 网络传输
├── backend/                 # 后端接收程序
│   └── receiver.py          # 数据接收与显示
├── data/                    # 数据保存目录
│   ├── dht11/               # DHT11数据
│   ├── pixhawk/             # Pixhawk数据
│   └── radar/               # 雷达数据
└── logs/                    # 日志目录
```

## 硬件接线

### DHT11温湿度传感器
```
DHT11 VCC  -> 树莓派 3.3V (Pin 1)
DHT11 DATA -> 树莓派 GPIO4 (Pin 7)
DHT11 GND  -> 树莓派 GND (Pin 9)
```

### WH-269 LED灯
```
LED正极(+) -> 树莓派 GPIO17 (Pin 11) [串联220Ω电阻]
LED负极(-) -> 树莓派 GND (Pin 14)
```

### Pixhawk飞控
```
Pixhawk TELEM2 -> 树莓派 UART (GPIO14/15, /dev/ttyAMA0)
波特率: 57600
```
注意：需先禁用树莓派的串口控制台：
```bash
sudo raspi-config
# Interface Options -> Serial -> No -> Yes
```

### 摄像头
```
USB摄像头 -> 树莓派 USB接口
或 CSI摄像头 -> 树莓派 CSI接口
```

### 雷达
根据雷达类型选择连接方式：
- **串口雷达**: USB转串口 -> 树莓派 USB接口 (/dev/ttyUSB0)
- **网络雷达**: 网线/WiFi -> 局域网

## 快速开始

### 1. 上传到树莓派

将项目文件夹上传到树莓派的 `/home/pi/multi_sensor_system/` 目录：
```bash
scp -r ./multi_sensor_system pi@raspberrypi.local:/home/pi/
```

### 2. 安装与配置

#### 2.1 修改配置文件

编辑 `config.py`，修改后端IP地址：
```python
# 改为你的后端电脑IP
BACKEND_IP = "192.168.1.100"
```

根据硬件实际连接修改：
- GPIO引脚号
- 串口设备路径
- 波特率
- 摄像头设备号

#### 2.2 安装服务（自动上电启动）

```bash
cd /home/pi/multi_sensor_system
chmod +x install_service.sh
sudo ./install_service.sh
```

安装完成后，树莓派上电会自动运行。

### 3. 手动运行（调试时使用）

```bash
cd /home/pi/multi_sensor_system
python3 main.py
```

按 `Ctrl+C` 停止。

### 4. 运行后端接收程序

在局域网内的电脑(PC/服务器)上：

```bash
# 安装依赖
pip install opencv-python numpy

# 运行接收程序
cd backend
python receiver.py
```

按 `q` 键退出视频显示窗口。

## 常用命令

```bash
# 查看服务状态
sudo systemctl status sensor_system.service

# 查看实时日志
sudo journalctl -u sensor_system.service -f

# 停止服务
sudo systemctl stop sensor_system.service

# 重启服务
sudo systemctl restart sensor_system.service

# 禁用开机自启
sudo systemctl disable sensor_system.service

# 启用开机自启
sudo systemctl enable sensor_system.service
```

## 数据文件

数据按天保存为CSV格式：

```
data/
├── dht11/dht11_20250712.csv
├── pixhawk/pixhawk_20250712.csv
└── radar/radar_20250712.csv
```

CSV格式示例（DHT11）：
```csv
timestamp,datetime,temperature,humidity
1752301200.5,2025-07-12 10:20:00,25.3,60.5
```

默认保留30天的数据，超期自动清理。

## 网络协议

### 摄像头视频流 (UDP 5000)
- 数据格式: 二进制JPEG帧，UDP分片传输
- 包头: `[帧序号:4字节][总包数:2字节][当前包:2字节][数据长度:2字节]`

### 传感器数据 (UDP 5001-5003)
- 数据格式: JSON字符串
- 示例（DHT11）:
```json
{
  "type": "dht11",
  "timestamp": 1752301200.5,
  "temperature": 25.3,
  "humidity": 60.5,
  "unit_temp": "C",
  "unit_hum": "%"
}
```

### 心跳包 (UDP 5004)
```json
{
  "type": "heartbeat",
  "timestamp": 1752301200.5,
  "system": "RaspberryPi_SensorHub",
  "status": "running",
  "cpu_percent": 15.2,
  "mem_percent": 45.0,
  "disk_percent": 32.1
}
```

## 故障排查

### 摄像头无法打开
```bash
# 检查摄像头设备
ls /dev/video*
v4l2-ctl --list-devices

# 如果无设备，检查USB连接或启用CSI摄像头
sudo raspi-config
# Interface Options -> Camera -> Yes
```

### DHT11读取失败
- 检查GPIO接线是否正确
- 确保安装了 `Adafruit_DHT` 库
- 检查GPIO权限：`sudo usermod -a -G gpio pi`

### Pixhawk无法连接
- 检查串口接线 (TX/RX是否交叉)
- 确认波特率与飞控设置一致
- 禁用串口控制台：`sudo raspi-config`
- 检查设备：`ls /dev/ttyAMA* /dev/ttyUSB* /dev/ttyACM*`

### 服务无法启动
```bash
# 查看详细错误
sudo journalctl -u sensor_system.service -n 50

# 手动运行查看错误
python3 /home/pi/multi_sensor_system/main.py
```

## 注意事项

1. **首次使用前**：务必修改 `config.py` 中的 `BACKEND_IP` 为实际后端IP
2. **GPIO权限**：确保用户有GPIO访问权限，或使用root运行
3. **防火墙**：确保树莓派和后端电脑的防火墙允许UDP端口 5000-5004
4. **WiFi连接**：确保树莓派已连接到与后端相同的局域网
5. **模拟模式**：如果在非树莓派环境运行，各模块会自动切换到模拟模式生成假数据

## License

MIT License
