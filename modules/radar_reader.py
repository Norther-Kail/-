"""
雷达数据读取模块 - 支持串口雷达、UDP雷达和模拟模式
数据需要保存到本地并发送到后端

常见雷达支持:
- 超声波雷达: 串口输出距离数据
- 激光雷达(LiDAR): 如RPLIDAR、YDLIDAR等
- 毫米波雷达: 如MR72等

请根据实际雷达型号修改_parse_data方法
"""
import logging
import threading
import time
import json
import struct
from modules.shared_state import shared_state

logger = logging.getLogger(__name__)

# 尝试导入pyserial
try:
    import serial
    SERIAL_AVAILABLE = True
except ImportError:
    logger.warning("pyserial未安装，雷达模块串口功能不可用")
    SERIAL_AVAILABLE = False


class RadarReader:
    """雷达数据读取器"""

    def __init__(self, radar_type, serial_port, serial_baudrate,
                 udp_ip, udp_port, read_interval,
                 network_sender, data_manager, running_flag):
        self.radar_type = radar_type
        self.serial_port = serial_port
        self.serial_baudrate = serial_baudrate
        self.udp_ip = udp_ip
        self.udp_port = udp_port
        self.read_interval = read_interval
        self.sender = network_sender
        self.data_manager = data_manager
        self.running = running_flag
        self.thread = None
        self.serial_conn = None
        self.udp_sock = None

        # 如果串口不可用且要求串口模式，切换到模拟
        if radar_type == "serial" and not SERIAL_AVAILABLE:
            logger.warning("串口库不可用，雷达切换到模拟模式")
            self.radar_type = "mock"

    def _init_serial(self):
        """初始化串口连接"""
        try:
            self.serial_conn = serial.Serial(
                port=self.serial_port,
                baudrate=self.serial_baudrate,
                bytesize=serial.EIGHTBITS,
                parity=serial.PARITY_NONE,
                stopbits=serial.STOPBITS_ONE,
                timeout=1
            )
            logger.info("雷达串口连接成功: %s@%d", self.serial_port, self.serial_baudrate)
            return True
        except Exception as e:
            logger.error("雷达串口连接失败: %s", e)
            return False

    def _init_udp(self):
        """初始化UDP接收"""
        try:
            import socket
            self.udp_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            self.udp_sock.bind((self.udp_ip, self.udp_port))
            self.udp_sock.settimeout(1.0)
            logger.info("雷达UDP监听已启动: %s:%d", self.udp_ip, self.udp_port)
            return True
        except Exception as e:
            logger.error("雷达UDP初始化失败: %s", e)
            return False

    def _parse_data(self, raw_data):
        """
        解析雷达原始数据
        请根据实际雷达型号修改此方法

        返回值应为字典，包含雷达数据
        """
        # 示例1: 超声波雷达简单文本格式 "DIST:123.45\n"
        try:
            text = raw_data.decode('utf-8', errors='ignore').strip()
            if text.startswith("DIST:"):
                distance = float(text.split(":")[1])
                return {"distance": distance, "unit": "cm"}
        except:
            pass

        # 示例2: 二进制格式（如某些激光雷达）
        # 请根据雷达协议文档修改
        if len(raw_data) >= 4:
            try:
                # 假设前4字节是距离（uint32，单位mm）
                distance = struct.unpack('>I', raw_data[:4])[0]
                return {"distance": distance / 10.0, "unit": "cm", "raw_len": len(raw_data)}
            except:
                pass

        # 默认返回原始数据
        return {"raw": raw_data.hex() if isinstance(raw_data, bytes) else str(raw_data),
                "raw_len": len(raw_data)}

    def _read_serial(self):
        """从串口读取数据"""
        if self.serial_conn and self.serial_conn.in_waiting > 0:
            try:
                raw = self.serial_conn.readline()
                if raw:
                    return self._parse_data(raw)
            except Exception as e:
                logger.error("雷达串口读取异常: %s", e)
        return None

    def _read_udp(self):
        """从UDP读取数据"""
        if self.udp_sock:
            try:
                data, addr = self.udp_sock.recvfrom(4096)
                if data:
                    return self._parse_data(data)
            except socket.timeout:
                pass
            except Exception as e:
                logger.error("雷达UDP读取异常: %s", e)
        return None

    def _generate_mock_data(self):
        """生成模拟雷达数据"""
        import random
        import math

        t = time.time()
        # 模拟扫描数据：每秒转一圈（360度），更像真实雷达扫描速度
        angle = int(t * 360) % 360
        # 距离随角度变化，模拟障碍物分布
        distance = 80 + 40 * math.sin(math.radians(angle * 3)) + random.random() * 15

        return {
            "angle": angle,
            "distance": round(max(10, distance), 2),
            "unit": "cm",
            "strength": int(100 + random.random() * 155),
            "scan_mode": "mock"
        }

    def _read_loop(self):
        """读取主循环"""
        if self.radar_type == "serial":
            if not self._init_serial():
                logger.warning("雷达串口初始化失败，切换到模拟模式")
                self.radar_type = "mock"
        elif self.radar_type == "udp":
            if not self._init_udp():
                logger.warning("雷达UDP初始化失败，切换到模拟模式")
                self.radar_type = "mock"

        while self.running.is_set():
            try:
                timestamp = time.time()
                data = None

                if self.radar_type == "serial":
                    data = self._read_serial()
                    if data is None:
                        time.sleep(0.01)
                        continue
                elif self.radar_type == "udp":
                    data = self._read_udp()
                    if data is None:
                        time.sleep(0.01)
                        continue
                else:
                    # 模拟模式
                    data = self._generate_mock_data()
                    time.sleep(self.read_interval)

                if data:
                    payload = {
                        "type": "radar",
                        "timestamp": timestamp,
                        "radar_type": self.radar_type,
                        "data": data
                    }

                    # 发送到后端
                    self.sender.send_json(payload)

                    # 保存到本地
                    self.data_manager.save_radar(timestamp, data)

                    # 保存到共享状态供Web服务器读取
                    shared_state.set_data("radar", payload)

                    logger.debug("雷达: %s", json.dumps(data, ensure_ascii=False))

            except Exception as e:
                logger.error("雷达循环异常: %s", e)
                time.sleep(0.5)

    def start(self):
        """启动雷达读取线程"""
        self.running.set()
        self.thread = threading.Thread(target=self._read_loop, daemon=True)
        self.thread.start()
        logger.info("雷达读取线程已启动 (类型: %s)", self.radar_type)
        return True

    def stop(self):
        """停止雷达读取"""
        self.running.clear()
        if self.thread and self.thread.is_alive():
            self.thread.join(timeout=3)
        if self.serial_conn:
            try:
                self.serial_conn.close()
            except:
                pass
            self.serial_conn = None
        if self.udp_sock:
            try:
                self.udp_sock.close()
            except:
                pass
            self.udp_sock = None
        logger.info("雷达读取已停止")
