"""
DHT11温湿度传感器模块 - 每秒读取一次数据
数据需要保存到本地并发送到后端
"""
import logging
import threading
import time
import json
from modules.shared_state import shared_state

logger = logging.getLogger(__name__)

# 尝试导入Adafruit_DHT，如果失败则使用模拟模式
try:
    import Adafruit_DHT
    SIMULATION_MODE = False
except ImportError:
    logger.warning("Adafruit_DHT未安装，DHT11模块以模拟模式运行")
    SIMULATION_MODE = True


class DHT11Sensor:
    """DHT11温湿度传感器读取器"""

    def __init__(self, gpio_pin, read_interval,
                 network_sender, data_manager, running_flag):
        self.gpio_pin = gpio_pin
        self.read_interval = read_interval
        self.sender = network_sender
        self.data_manager = data_manager
        self.running = running_flag
        self.thread = None
        self.sensor_type = Adafruit_DHT.DHT11 if not SIMULATION_MODE else None
        # 模拟模式下用于平滑变化的记录值
        self._last_temp = None
        self._last_hum = None

    def _read_sensor(self):
        """读取传感器数据"""
        if SIMULATION_MODE:
            import random
            # 首次读取：基础随机值；后续：基于上次值平滑变化
            if self._last_temp is None:
                self._last_temp = round(22 + random.random() * 6, 1)  # 22-28度初始
                self._last_hum = round(50 + random.random() * 15, 1)  # 50-65%初始
            else:
                # 温度变化幅度限制在±2度内
                delta_temp = round(random.uniform(-2.0, 2.0), 1)
                delta_hum = round(random.uniform(-3.0, 3.0), 1)
                self._last_temp = round(max(15, min(35, self._last_temp + delta_temp)), 1)
                self._last_hum = round(max(30, min(80, self._last_hum + delta_hum)), 1)
            return self._last_temp, self._last_hum

        try:
            humidity, temperature = Adafruit_DHT.read_retry(
                self.sensor_type, self.gpio_pin, retries=3, delay_seconds=0.5
            )
            if humidity is not None and temperature is not None:
                return round(temperature, 1), round(humidity, 1)
            else:
                logger.warning("DHT11读取失败，返回None")
                return None, None
        except Exception as e:
            logger.error("DHT11读取异常: %s", e)
            return None, None

    def _read_loop(self):
        """读取主循环"""
        while self.running.is_set():
            try:
                timestamp = time.time()
                temperature, humidity = self._read_sensor()

                if temperature is not None and humidity is not None:
                    data = {
                        "type": "dht11",
                        "timestamp": timestamp,
                        "temperature": temperature,
                        "humidity": humidity,
                        "unit_temp": "C",
                        "unit_hum": "%"
                    }

                    # 发送到后端
                    self.sender.send_json(data)

                    # 保存到本地
                    self.data_manager.save_dht11(timestamp, temperature, humidity)

                    # 保存到共享状态供Web服务器读取
                    shared_state.set_data("dht11", data)

                    logger.debug("DHT11: %.1fC, %.1f%%", temperature, humidity)
                else:
                    logger.warning("DHT11本次读取无效")

                # 等待下一次读取
                time.sleep(self.read_interval)

            except Exception as e:
                logger.error("DHT11循环异常: %s", e)
                time.sleep(1)

    def start(self):
        """启动DHT11读取线程"""
        self.running.set()
        self.thread = threading.Thread(target=self._read_loop, daemon=True)
        self.thread.start()
        mode_str = "模拟" if SIMULATION_MODE else "硬件"
        logger.info("DHT11传感器线程已启动 (%s模式, 间隔: %.1f秒)",
                   mode_str, self.read_interval)
        return True

    def stop(self):
        """停止DHT11读取"""
        self.running.clear()
        if self.thread and self.thread.is_alive():
            self.thread.join(timeout=3)
        logger.info("DHT11传感器已停止")
