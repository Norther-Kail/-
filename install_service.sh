#!/bin/bash
# ============================================================
# 树莓派多传感器系统 - systemd服务安装脚本
# 适配 Debian trixie (PEP 668 + 虚拟环境方案)
# ============================================================
# 使用方法:
#   chmod +x install_service.sh
#   sudo ./install_service.sh
# ============================================================

set -e

SERVICE_NAME="sensor_system"
SERVICE_FILE="sensor_system.service"
INSTALL_DIR="/home/pi/multi_sensor_system"
SERVICE_PATH="/etc/systemd/system/${SERVICE_FILE}"
VENV_DIR="${INSTALL_DIR}/venv"
VENV_PYTHON="${VENV_DIR}/bin/python3"
VENV_PIP="${VENV_DIR}/bin/pip"

echo "========================================"
echo "树莓派多传感器系统 - 安装自启动服务"
echo "========================================"

# 检查root权限
if [ "$EUID" -ne 0 ]; then
    echo "错误: 请使用 sudo 运行此脚本"
    exit 1
fi

# 检查目标目录
echo "[1/7] 检查安装目录..."
if [ ! -d "$INSTALL_DIR" ]; then
    echo "创建安装目录: $INSTALL_DIR"
    mkdir -p "$INSTALL_DIR"
    chown pi:pi "$INSTALL_DIR"
fi

# 复制文件到目标目录
echo "[2/7] 复制项目文件..."
cp -r ./* "$INSTALL_DIR/" 2>/dev/null || true
chown -R pi:pi "$INSTALL_DIR"
chmod +x "$INSTALL_DIR/main.py"
chmod +x "$INSTALL_DIR/install_service.sh"

echo "[3/7] 安装系统依赖..."
apt-get update -qq

# 安装系统级Python和工具（trixie中libgpiod2已更名或内置）
apt-get install -y -qq python3-pip python3-venv python3-full \
    python3-opencv python3-serial python3-numpy \
    libjpeg-dev zlib1g-dev libfreetype6-dev 2>/dev/null || true

# 如果没装python3-opencv，尝试装python3-cv2
apt-get install -y -qq python3-cv2 2>/dev/null || true

echo "[4/7] 创建Python虚拟环境..."
# 使用 --system-site-packages 让venv能访问系统的python3-opencv
if [ ! -d "$VENV_DIR" ]; then
    sudo -u pi python3 -m venv "$VENV_DIR" --system-site-packages
fi

# 升级venv内的pip
sudo -u pi "$VENV_PIP" install --upgrade pip setuptools wheel -q

echo "[5/7] 安装Python包到虚拟环境..."
# 基础依赖
sudo -u pi "$VENV_PIP" install -q numpy pyserial psutil 2>/dev/null || true

# 图像/视频（如果系统没装opencv，从pip装）
python3 -c "import cv2" 2>/dev/null || sudo -u pi "$VENV_PIP" install -q opencv-python 2>/dev/null || true

# GPIO控制
sudo -u pi "$VENV_PIP" install -q RPi.GPIO 2>/dev/null || echo "警告: RPi.GPIO安装失败，将在模拟模式运行LED"

# DHT11传感器
sudo -u pi "$VENV_PIP" install -q Adafruit_DHT 2>/dev/null || echo "警告: Adafruit_DHT安装失败，将在模拟模式运行DHT11"

# Pixhawk MAVLink
sudo -u pi "$VENV_PIP" install -q pymavlink 2>/dev/null || echo "警告: pymavlink安装失败，将在模拟模式运行Pixhawk"

echo "[6/7] 安装systemd服务..."
# 生成服务文件，使用虚拟环境的Python
 cat > "$SERVICE_PATH" <<EOF
[Unit]
Description=树莓派多传感器数据采集系统
After=network.target
Wants=network.target

[Service]
Type=simple
User=pi
Group=pi
WorkingDirectory=$INSTALL_DIR
Environment="PYTHONPATH=$INSTALL_DIR"
Environment="PYTHONUNBUFFERED=1"
ExecStart=$VENV_PYTHON $INSTALL_DIR/main.py
Restart=always
RestartSec=5
TimeoutStopSec=10
KillSignal=SIGTERM
StandardOutput=journal
StandardError=journal
SyslogIdentifier=sensor_system

[Install]
WantedBy=multi-user.target
EOF

# 重新加载systemd
systemctl daemon-reload

echo "[7/7] 启用并启动服务..."
# 设置开机自启
systemctl enable "$SERVICE_FILE"

# 启动服务
systemctl start "$SERVICE_FILE"

echo ""
echo "========================================"
echo "安装完成!"
echo "========================================"
echo ""
echo "服务名称: $SERVICE_NAME"
echo "安装目录: $INSTALL_DIR"
echo "虚拟环境: $VENV_DIR"
echo "Python路径: $VENV_PYTHON"
echo ""
echo "常用命令:"
echo "  查看状态: sudo systemctl status $SERVICE_FILE"
echo "  查看日志: sudo journalctl -u $SERVICE_FILE -f"
echo "  停止服务: sudo systemctl stop $SERVICE_FILE"
echo "  重启服务: sudo systemctl restart $SERVICE_FILE"
echo "  禁用自启: sudo systemctl disable $SERVICE_FILE"
echo ""
echo "配置文件: $INSTALL_DIR/config.py"
echo "数据保存: $INSTALL_DIR/data/"
echo ""
