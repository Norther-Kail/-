"""
WH-269 LED灯控制模块 - 每2秒亮一次
WH-269数据不保存到本地
"""
import logging
import threading
import time

logger = logging.getLogger(__name__)

# 尝试导入RPi.GPIO，如果失败则使用模拟模式
try:
    import RPi.GPIO as GPIO
    SIMULATION_MODE = False
except ImportError:
    logger.warning("RPi.GPIO未安装，LED模块以模拟模式运行")
    SIMULATION_MODE = True


class WH269LED:
    """WH-269 LED灯控制器 - 每2秒闪烁一次"""

    def __init__(self, gpio_pin, on_duration, off_duration, running_flag):
        self.gpio_pin = gpio_pin
        self.on_duration = on_duration
        self.off_duration = off_duration
        self.running = running_flag
        self.thread = None
        self._initialized = False

    def _init_gpio(self):
        """初始化GPIO"""
        if SIMULATION_MODE:
            logger.info("LED模拟模式: GPIO引脚 %d 模拟初始化", self.gpio_pin)
            return True

        try:
            GPIO.setmode(GPIO.BCM)
            GPIO.setup(self.gpio_pin, GPIO.OUT)
            GPIO.output(self.gpio_pin, GPIO.LOW)
            self._initialized = True
            logger.info("LED GPIO初始化成功: BCM %d", self.gpio_pin)
            return True
        except Exception as e:
            logger.error("LED GPIO初始化失败: %s", e)
            return False

    def _set_led(self, state):
        """设置LED状态"""
        if SIMULATION_MODE:
            status = "亮" if state else "灭"
            logger.debug("LED模拟: %s", status)
            return

        try:
            GPIO.output(self.gpio_pin, GPIO.HIGH if state else GPIO.LOW)
        except Exception as e:
            logger.error("LED控制失败: %s", e)

    def _blink_loop(self):
        """闪烁主循环"""
        if not self._init_gpio():
            logger.error("LED初始化失败，闪烁循环不启动")
            return

        while self.running.is_set():
            try:
                # 亮灯
                self._set_led(True)
                # 发送LED状态到网络（用于后端显示，但不保存）
                # 这里可以选择发送状态，但按需求不保存
                time.sleep(self.on_duration)

                if not self.running.is_set():
                    break

                # 灭灯
                self._set_led(False)
                time.sleep(self.off_duration)

            except Exception as e:
                logger.error("LED闪烁循环异常: %s", e)
                time.sleep(0.5)

        # 退出时确保灯关闭
        self._set_led(False)

    def start(self):
        """启动LED闪烁线程"""
        self.running.set()
        self.thread = threading.Thread(target=self._blink_loop, daemon=True)
        self.thread.start()
        logger.info("WH-269 LED闪烁线程已启动 (周期: %.1f秒)",
                   self.on_duration + self.off_duration)
        return True

    def stop(self):
        """停止LED闪烁"""
        self.running.clear()
        if self.thread and self.thread.is_alive():
            self.thread.join(timeout=3)

        self._set_led(False)

        if not SIMULATION_MODE and self._initialized:
            try:
                GPIO.cleanup(self.gpio_pin)
            except Exception as e:
                logger.error("LED GPIO清理失败: %s", e)

        logger.info("WH-269 LED已停止")
