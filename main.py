#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
树莓派多传感器数据采集系统 - 主程序
=====================================
功能:
1. 摄像头视频流 -> 局域网UDP传输 + Web查看 (不保存)
2. WH-269 LED灯 -> 每2秒闪烁一次 (不保存)
3. DHT11温湿度  -> 每秒读取，保存+发送+Web查看
4. Pixhawk飞控  -> 实时读取，保存+发送+Web查看
5. 雷达数据      -> 实时读取，保存+发送+Web查看
6. Web服务器     -> 浏览器访问查看视频和所有数据

上电自启动配置: sensor_system.service (systemd)
"""
import os
import sys
import time
import signal
import logging
import threading
from datetime import datetime

# 确保能导入modules
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import config
from modules.network_sender import NetworkSender
from modules.data_manager import DataManager
from modules.camera_stream import CameraStream
from modules.wh269_led import WH269LED
from modules.dht11_sensor import DHT11Sensor
from modules.pixhawk_reader import PixhawkReader
from modules.radar_reader import RadarReader
from modules.web_server import run_web_server
from modules.shared_state import shared_state
from modules.http_uploader import HttpUploader


# ============================================================
# 全局状态
# ============================================================
running = threading.Event()
running.set()

# 模块实例
modules = {}
senders = {}
data_manager = None
http_uploader = None


def setup_logging():
    """配置日志"""
    log_level = getattr(logging, config.LOG_LEVEL.upper(), logging.INFO)
    log_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "logs")
    os.makedirs(log_dir, exist_ok=True)

    log_file = os.path.join(log_dir, f"system_{datetime.now().strftime('%Y%m%d')}.log")

    logging.basicConfig(
        level=log_level,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        handlers=[
            logging.FileHandler(log_file, encoding="utf-8"),
            logging.StreamHandler(sys.stdout)
        ]
    )

    logger = logging.getLogger(__name__)
    logger.info("=" * 60)
    logger.info("树莓派多传感器数据采集系统启动")
    logger.info("=" * 60)
    return logger


def signal_handler(signum, frame):
    """信号处理 - 优雅退出"""
    logger = logging.getLogger(__name__)
    logger.info("收到信号 %d，正在关闭系统...", signum)
    running.clear()


def heartbeat_loop():
    """心跳发送循环"""
    sender = senders.get("heartbeat")
    if not sender:
        return

    while running.is_set():
        try:
            import psutil
            cpu = psutil.cpu_percent(interval=None)
            mem = psutil.virtual_memory().percent
            disk = psutil.disk_usage('/').percent
        except:
            cpu = mem = disk = -1

        data = {
            "type": "heartbeat",
            "timestamp": time.time(),
            "system": config.SYSTEM_NAME,
            "status": "running",
            "cpu_percent": cpu,
            "mem_percent": mem,
            "disk_percent": disk
        }
        sender.send_json(data)
        shared_state.set_data("heartbeat", data)
        time.sleep(config.HEARTBEAT_INTERVAL)


def cleanup_old_data():
    """定期清理旧数据"""
    while running.is_set():
        time.sleep(3600)  # 每小时检查一次
        if data_manager:
            data_manager.cleanup_old_files()


def main():
    """主函数"""
    global data_manager, modules, senders
    http_uploader = None

    logger = setup_logging()

    # 注册信号处理
    signal.signal(signal.SIGTERM, signal_handler)
    signal.signal(signal.SIGINT, signal_handler)

    # ============================================================
    # 初始化网络发送器
    # ============================================================
    logger.info("初始化网络发送器... 模式: %s", config.SEND_MODE)
    senders["camera"] = NetworkSender(
        port=config.CAMERA_PORT, send_mode=config.SEND_MODE,
        backend_ip=config.BACKEND_IP, broadcast_ip=config.BROADCAST_IP,
        multicast_group=config.MULTICAST_GROUP)
    senders["dht11"] = NetworkSender(
        port=config.DHT11_PORT, send_mode=config.SEND_MODE,
        backend_ip=config.BACKEND_IP, broadcast_ip=config.BROADCAST_IP,
        multicast_group=config.MULTICAST_GROUP)
    senders["pixhawk"] = NetworkSender(
        port=config.PIXHAWK_PORT, send_mode=config.SEND_MODE,
        backend_ip=config.BACKEND_IP, broadcast_ip=config.BROADCAST_IP,
        multicast_group=config.MULTICAST_GROUP)
    senders["radar"] = NetworkSender(
        port=config.RADAR_PORT, send_mode=config.SEND_MODE,
        backend_ip=config.BACKEND_IP, broadcast_ip=config.BROADCAST_IP,
        multicast_group=config.MULTICAST_GROUP)
    senders["heartbeat"] = NetworkSender(
        port=config.HEARTBEAT_PORT, send_mode=config.SEND_MODE,
        backend_ip=config.BACKEND_IP, broadcast_ip=config.BROADCAST_IP,
        multicast_group=config.MULTICAST_GROUP)

    # ============================================================
    # 初始化数据管理器
    # ============================================================
    logger.info("初始化数据管理器...")
    data_manager = DataManager(config.DATA_SAVE_DIR, config.LOG_RETENTION_DAYS)

    # ============================================================
    # 初始化并启动各模块
    # ============================================================

    # 1. 摄像头视频流 (不保存)
    logger.info("启动摄像头模块...")
    modules["camera"] = CameraStream(
        device=config.CAMERA_DEVICE,
        width=config.CAMERA_WIDTH,
        height=config.CAMERA_HEIGHT,
        fps=config.CAMERA_FPS,
        jpeg_quality=config.JPEG_QUALITY,
        network_sender=senders["camera"],
        running_flag=running
    )
    modules["camera"].start()

    # 2. WH-269 LED灯 (不保存)
    logger.info("启动WH-269 LED模块...")
    modules["wh269"] = WH269LED(
        gpio_pin=config.WH269_GPIO_PIN,
        on_duration=config.WH269_ON_DURATION,
        off_duration=config.WH269_OFF_DURATION,
        running_flag=running
    )
    modules["wh269"].start()

    # 3. DHT11温湿度 (保存+发送)
    logger.info("启动DHT11模块...")
    modules["dht11"] = DHT11Sensor(
        gpio_pin=config.DHT11_GPIO_PIN,
        read_interval=config.DHT11_READ_INTERVAL,
        network_sender=senders["dht11"],
        data_manager=data_manager,
        running_flag=running
    )
    modules["dht11"].start()

    # 4. Pixhawk飞控 (保存+发送)
    logger.info("启动Pixhawk模块...")
    modules["pixhawk"] = PixhawkReader(
        serial_port=config.PIXHAWK_SERIAL_PORT,
        baudrate=config.PIXHAWK_BAUDRATE,
        request_interval=config.PIXHAWK_REQUEST_INTERVAL,
        network_sender=senders["pixhawk"],
        data_manager=data_manager,
        running_flag=running
    )
    modules["pixhawk"].start()

    # 5. 雷达 (保存+发送)
    logger.info("启动雷达模块...")
    modules["radar"] = RadarReader(
        radar_type=config.RADAR_TYPE,
        serial_port=config.RADAR_SERIAL_PORT,
        serial_baudrate=config.RADAR_SERIAL_BAUDRATE,
        udp_ip=config.RADAR_UDP_IP,
        udp_port=config.RADAR_UDP_PORT,
        read_interval=config.RADAR_READ_INTERVAL,
        network_sender=senders["radar"],
        data_manager=data_manager,
        running_flag=running
    )
    modules["radar"].start()

    # 启动心跳线程
    hb_thread = threading.Thread(target=heartbeat_loop, daemon=True)
    hb_thread.start()

    # 启动数据清理线程
    cleanup_thread = threading.Thread(target=cleanup_old_data, daemon=True)
    cleanup_thread.start()

    # 启动Web服务器线程
    if config.WEB_PORT > 0:
        web_thread = threading.Thread(
            target=run_web_server, args=(config.WEB_PORT,), daemon=True)
        web_thread.start()
        logger.info("Web服务器已启动: http://<树莓派IP>:%d", config.WEB_PORT)

    # 启动HTTP上传线程
    if getattr(config, 'HTTP_UPLOAD_ENABLED', False):
        http_uploader = HttpUploader(
            backend_ip=config.BACKEND_IP,
            backend_port=8080,
            upload_interval=getattr(config, 'HTTP_UPLOAD_INTERVAL', 1.0),
            running_flag=running
        )
        http_uploader.start()

    logger.info("所有模块已启动，系统运行中...")
    logger.info("按 Ctrl+C 或发送 SIGTERM 停止")

    # ============================================================
    # 主循环 - 等待退出信号
    # ============================================================
    try:
        while running.is_set():
            time.sleep(1)
    except KeyboardInterrupt:
        logger.info("用户中断")
        running.clear()

    # ============================================================
    # 优雅关闭
    # ============================================================
    logger.info("正在关闭所有模块...")

    for name, mod in modules.items():
        try:
            logger.info("关闭 %s ...", name)
            mod.stop()
        except Exception as e:
            logger.error("关闭 %s 失败: %s", name, e)

    # 关闭发送器
    for name, sender in senders.items():
        try:
            sender.close()
        except Exception as e:
            logger.error("关闭发送器 %s 失败: %s", name, e)

    # 关闭数据管理器
    if data_manager:
        data_manager.close()

    # 关闭HTTP上传
    if http_uploader:
        try:
            http_uploader.stop()
        except Exception as e:
            logger.error("关闭HTTP上传失败: %s", e)

    logger.info("系统已安全关闭")
    return 0


if __name__ == "__main__":
    sys.exit(main())
