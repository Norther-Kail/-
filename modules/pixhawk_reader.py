"""
Pixhawk飞控数据读取模块 - 实时读取MAVLink数据
数据需要保存到本地并发送到后端
"""
import logging
import threading
import time
import json
from modules.shared_state import shared_state

logger = logging.getLogger(__name__)

# 尝试导入pymavlink，如果失败则使用模拟模式
try:
    from pymavlink import mavutil
    MAVLINK_AVAILABLE = True
except ImportError:
    logger.warning("pymavlink未安装，Pixhawk模块以模拟模式运行")
    MAVLINK_AVAILABLE = False


class PixhawkReader:
    """Pixhawk飞控数据读取器"""

    def __init__(self, serial_port, baudrate, request_interval,
                 network_sender, data_manager, running_flag):
        self.serial_port = serial_port
        self.baudrate = baudrate
        self.request_interval = request_interval
        self.sender = network_sender
        self.data_manager = data_manager
        self.running = running_flag
        self.thread = None
        self.mav = None
        self.simulation_mode = not MAVLINK_AVAILABLE

    def _init_connection(self):
        """初始化MAVLink连接"""
        if self.simulation_mode:
            logger.info("Pixhawk模拟模式运行")
            return True

        try:
            self.mav = mavutil.mavlink_connection(
                self.serial_port,
                baud=self.baudrate,
                autoreconnect=True,
                retries=3
            )
            # 等待心跳
            self.mav.wait_heartbeat(timeout=10)
            logger.info("Pixhawk连接成功: %s@%d", self.serial_port, self.baudrate)

            # 方式1: MAVLink1 数据流请求（兼容ArduPilot）
            self.mav.mav.request_data_stream_send(
                self.mav.target_system,
                self.mav.target_component,
                mavutil.mavlink.MAV_DATA_STREAM_ALL,
                10,  # 10Hz
                1    # 启用
            )
            logger.info("已发送数据流请求 (MAV_DATA_STREAM_ALL@10Hz)")

            # 方式2: MAVLink2 SET_MESSAGE_INTERVAL（PX4更认这种方式）
            try:
                msg_ids = [0, 1, 24, 29, 30, 31, 32, 33, 35, 65, 74, 105, 108, 147]
                for msg_id in msg_ids:
                    self.mav.mav.command_long_send(
                        self.mav.target_system,
                        self.mav.target_component,
                        mavutil.mavlink.MAV_CMD_SET_MESSAGE_INTERVAL,
                        0,
                        msg_id,  # param1: message id
                        100000,  # param2: interval in us (100ms = 10Hz)
                        0, 0, 0, 0, 0
                    )
                    time.sleep(0.05)
                logger.info("已发送 SET_MESSAGE_INTERVAL 请求关键消息")
            except Exception as e2:
                logger.warning("SET_MESSAGE_INTERVAL 发送失败: %s", e2)

            # 发送心跳告诉飞控我们在监听（PX4需要这个才持续发数据）
            try:
                self.mav.mav.heartbeat_send(
                    mavutil.mavlink.MAV_TYPE_ONBOARD_CONTROLLER,
                    mavutil.mavlink.MAV_AUTOPILOT_INVALID,
                    0, 0, 0
                )
                logger.info("已发送伙伴心跳 (ONBOARD_CONTROLLER)")
            except Exception as e3:
                logger.warning("伙伴心跳发送失败: %s", e3)

            return True
        except Exception as e:
            logger.error("Pixhawk连接失败: %s", e)
            return False

    def _parse_message(self, msg):
        """解析MAVLink消息为字典"""
        data = {}
        try:
            msg_type = msg.get_type()
        except Exception:
            msg_type = getattr(msg, 'name', 'UNKNOWN')
        data["msg_type"] = msg_type

        if msg_type == "ATTITUDE":
            data["roll"] = round(getattr(msg, 'roll', 0), 4)
            data["pitch"] = round(getattr(msg, 'pitch', 0), 4)
            data["yaw"] = round(getattr(msg, 'yaw', 0), 4)
            data["rollspeed"] = round(getattr(msg, 'rollspeed', 0), 4)
            data["pitchspeed"] = round(getattr(msg, 'pitchspeed', 0), 4)
            data["yawspeed"] = round(getattr(msg, 'yawspeed', 0), 4)

        elif msg_type == "GLOBAL_POSITION_INT":
            data["lat"] = getattr(msg, 'lat', 0) / 1e7
            data["lon"] = getattr(msg, 'lon', 0) / 1e7
            data["alt"] = getattr(msg, 'alt', 0) / 1000.0
            data["relative_alt"] = getattr(msg, 'relative_alt', 0) / 1000.0
            data["vx"] = getattr(msg, 'vx', 0) / 100.0
            data["vy"] = getattr(msg, 'vy', 0) / 100.0
            data["vz"] = getattr(msg, 'vz', 0) / 100.0
            data["hdg"] = getattr(msg, 'hdg', 0) / 100.0

        elif msg_type == "VFR_HUD":
            data["airspeed"] = round(getattr(msg, 'airspeed', 0), 2)
            data["groundspeed"] = round(getattr(msg, 'groundspeed', 0), 2)
            data["heading"] = getattr(msg, 'heading', 0)
            data["throttle"] = getattr(msg, 'throttle', 0)
            data["alt"] = round(getattr(msg, 'alt', 0), 2)
            data["climb"] = round(getattr(msg, 'climb', 0), 2)

        elif msg_type == "SYS_STATUS":
            data["voltage_battery"] = getattr(msg, 'voltage_battery', 0) / 1000.0
            data["current_battery"] = getattr(msg, 'current_battery', 0) / 100.0
            data["battery_remaining"] = getattr(msg, 'battery_remaining', 0)

        elif msg_type == "HEARTBEAT":
            data["custom_mode"] = getattr(msg, 'custom_mode', 0)
            data["base_mode"] = getattr(msg, 'base_mode', 0)
            data["system_status"] = getattr(msg, 'system_status', 0)

        elif msg_type == "RAW_IMU":
            data["xacc"] = getattr(msg, 'xacc', 0)
            data["yacc"] = getattr(msg, 'yacc', 0)
            data["zacc"] = getattr(msg, 'zacc', 0)
            data["xgyro"] = getattr(msg, 'xgyro', 0)
            data["ygyro"] = getattr(msg, 'ygyro', 0)
            data["zgyro"] = getattr(msg, 'zgyro', 0)

        elif msg_type == "GPS_RAW_INT":
            data["lat"] = getattr(msg, 'lat', 0) / 1e7
            data["lon"] = getattr(msg, 'lon', 0) / 1e7
            data["alt"] = getattr(msg, 'alt', 0) / 1000.0
            data["eph"] = getattr(msg, 'eph', 0)
            data["epv"] = getattr(msg, 'epv', 0)
            data["vel"] = getattr(msg, 'vel', 0) / 100.0
            data["cog"] = getattr(msg, 'cog', 0) / 100.0
            data["fix_type"] = getattr(msg, 'fix_type', 0)
            data["satellites_visible"] = getattr(msg, 'satellites_visible', 0)

        elif msg_type == "ATTITUDE_QUATERNION":
            data["q1"] = round(getattr(msg, 'q1', 0), 4)
            data["q2"] = round(getattr(msg, 'q2', 0), 4)
            data["q3"] = round(getattr(msg, 'q3', 0), 4)
            data["q4"] = round(getattr(msg, 'q4', 0), 4)
            data["rollspeed"] = round(getattr(msg, 'rollspeed', 0), 4)
            data["pitchspeed"] = round(getattr(msg, 'pitchspeed', 0), 4)
            data["yawspeed"] = round(getattr(msg, 'yawspeed', 0), 4)

        elif msg_type == "SCALED_IMU2":
            data["xacc"] = getattr(msg, 'xacc', 0)
            data["yacc"] = getattr(msg, 'yacc', 0)
            data["zacc"] = getattr(msg, 'zacc', 0)
            data["xgyro"] = getattr(msg, 'xgyro', 0)
            data["ygyro"] = getattr(msg, 'ygyro', 0)
            data["zgyro"] = getattr(msg, 'zgyro', 0)
            data["xmag"] = getattr(msg, 'xmag', 0)
            data["ymag"] = getattr(msg, 'ymag', 0)
            data["zmag"] = getattr(msg, 'zmag', 0)

        elif msg_type == "LOCAL_POSITION_NED":
            data["x"] = round(getattr(msg, 'x', 0), 2)
            data["y"] = round(getattr(msg, 'y', 0), 2)
            data["z"] = round(getattr(msg, 'z', 0), 2)
            data["vx"] = round(getattr(msg, 'vx', 0), 2)
            data["vy"] = round(getattr(msg, 'vy', 0), 2)
            data["vz"] = round(getattr(msg, 'vz', 0), 2)

        elif msg_type == "SCALED_PRESSURE":
            data["press_abs"] = getattr(msg, 'press_abs', 0)
            data["press_diff"] = getattr(msg, 'press_diff', 0)
            data["temperature"] = getattr(msg, 'temperature', 0) / 100.0

        elif msg_type == "BATTERY_STATUS":
            data["id"] = getattr(msg, 'id', 0)
            data["temperature"] = getattr(msg, 'temperature', 0)
            data["current_battery"] = round(getattr(msg, 'current_battery', 0) / 100.0, 2)
            data["current_consumed"] = getattr(msg, 'current_consumed', 0)
            data["energy_consumed"] = getattr(msg, 'energy_consumed', 0)
            data["battery_remaining"] = getattr(msg, 'battery_remaining', 0)
            data["charge_state"] = getattr(msg, 'charge_state', 0)
            voltages = getattr(msg, 'voltages', [])
            if voltages and len(voltages) >= 3:
                data["cell1"] = round(voltages[0] / 1000.0, 3)
                data["cell2"] = round(voltages[1] / 1000.0, 3)
                data["cell3"] = round(voltages[2] / 1000.0, 3)

        elif msg_type == "RC_CHANNELS_RAW":
            data["chan1_raw"] = getattr(msg, 'chan1_raw', 0)
            data["chan2_raw"] = getattr(msg, 'chan2_raw', 0)
            data["chan3_raw"] = getattr(msg, 'chan3_raw', 0)
            data["chan4_raw"] = getattr(msg, 'chan4_raw', 0)
            data["rssi"] = getattr(msg, 'rssi', 0)

        elif msg_type == "SERVO_OUTPUT_RAW":
            data["servo1_raw"] = getattr(msg, 'servo1_raw', 0)
            data["servo2_raw"] = getattr(msg, 'servo2_raw', 0)
            data["servo3_raw"] = getattr(msg, 'servo3_raw', 0)
            data["servo4_raw"] = getattr(msg, 'servo4_raw', 0)

        elif msg_type == "HWSTATUS":
            data["Vcc"] = getattr(msg, 'Vcc', 0) / 1000.0
            data["I2Cerr"] = getattr(msg, 'I2Cerr', 0)

        elif msg_type == "SYSTEM_TIME":
            data["time_unix_usec"] = getattr(msg, 'time_unix_usec', 0)
            data["time_boot_ms"] = getattr(msg, 'time_boot_ms', 0)

        elif msg_type == "MISSION_CURRENT":
            data["seq"] = getattr(msg, 'seq', 0)
            data["total"] = getattr(msg, 'total', 0)

        elif msg_type == "STATUSTEXT":
            data["severity"] = getattr(msg, 'severity', 0)
            data["text"] = getattr(msg, 'text', '')

        else:
            # 通用处理：尝试多种方式提取字段
            fields = []
            try:
                fields = list(msg._fieldnames)
            except Exception:
                try:
                    d = msg.to_dict()
                    for k, v in d.items():
                        if v is not None and isinstance(v, (int, float, str, bool)):
                            data[k] = v
                    fields = []
                except Exception:
                    try:
                        fields = [f for f in dir(msg) if not f.startswith('_') and f not in ('name', 'id', 'fieldnames', 'get_type', 'to_dict')]
                    except Exception:
                        pass

            for field in fields:
                try:
                    val = getattr(msg, field)
                    if val is not None and isinstance(val, (int, float, str, bool)):
                        data[field] = val
                except Exception:
                    pass

        return data

    def _update_backend_data(self, data):
        """根据解析的MAVLink消息更新后端聚合数据"""
        msg_type = data.get("msg_type")
        kwargs = {}

        if msg_type == "GLOBAL_POSITION_INT":
            kwargs["longitude"] = data.get("lon")
            kwargs["latitude"] = data.get("lat")
            kwargs["altitude"] = data.get("relative_alt")

        elif msg_type == "GPS_RAW_INT":
            if data.get("lat") is not None:
                kwargs["latitude"] = data.get("lat")
            if data.get("lon") is not None:
                kwargs["longitude"] = data.get("lon")
            if data.get("alt") is not None:
                kwargs["altitude"] = data.get("alt")

        elif msg_type == "HEARTBEAT":
            # control_mode: 0=手动, 1=自动巡航 (简单映射)
            base_mode = data.get("base_mode", 0)
            kwargs["control_mode"] = 1 if base_mode & 1 else 0
            # status: 0=停机, 1=飞行中, 2=返航中
            system_status = data.get("system_status", 0)
            if system_status == 4:  # MAV_STATE_ACTIVE
                kwargs["status"] = 1
            elif system_status == 5:  # MAV_STATE_CRITICAL / 返航
                kwargs["status"] = 2
            else:
                kwargs["status"] = 0

        elif msg_type == "RC_CHANNELS_RAW":
            rssi = data.get("rssi")
            if rssi is not None:
                # RSSI 0-100 映射到信号强度 0-3
                if rssi >= 80:
                    kwargs["signal_strength"] = 3
                elif rssi >= 50:
                    kwargs["signal_strength"] = 2
                elif rssi >= 20:
                    kwargs["signal_strength"] = 1
                else:
                    kwargs["signal_strength"] = 0

        elif msg_type == "BATTERY_STATUS":
            kwargs["battery"] = data.get("battery_remaining")

        elif msg_type == "SYS_STATUS":
            if "battery_remaining" in data:
                kwargs["battery"] = data.get("battery_remaining")

        if kwargs:
            shared_state.update_backend_data(**kwargs)

    def _generate_mock_data(self):
        """生成模拟Pixhawk数据"""
        import random
        import math

        t = time.time()
        return {
            "msg_type": "ATTITUDE",
            "roll": round(math.sin(t) * 0.5, 4),
            "pitch": round(math.cos(t * 0.7) * 0.3, 4),
            "yaw": round(t % 6.28, 4),
            "lat": 39.9042 + random.random() * 0.001,
            "lon": 116.4074 + random.random() * 0.001,
            "alt": round(50 + random.random() * 10, 2),
            "airspeed": round(15 + random.random() * 5, 2),
            "groundspeed": round(12 + random.random() * 5, 2),
            "heading": int(random.random() * 360),
            "voltage_battery": round(12.6 - random.random() * 1.0, 2),
            "battery_remaining": int(80 + random.random() * 20)
        }

    def _read_loop(self):
        """读取主循环"""
        if not self.simulation_mode:
            if not self._init_connection():
                logger.warning("Pixhawk硬件连接失败，切换到模拟模式")
                self.simulation_mode = True

        last_request = 0
        last_msg_time = 0
        msg_count = 0
        first_hw_log = True

        while self.running.is_set():
            try:
                timestamp = time.time()

                if self.simulation_mode:
                    data = self._generate_mock_data()
                    time.sleep(0.2)
                else:
                    if first_hw_log:
                        logger.info("Pixhawk硬件读取循环启动，等待MAVLink消息...")
                        first_hw_log = False

                    # 使用阻塞式 recv_match 读取MAVLink消息（wait_heartbeat同机制，2秒超时）
                    msg = self.mav.recv_match(blocking=True, timeout=2.0)
                    if msg is None:
                        # 10秒没收到任何消息则报警告
                        if last_msg_time > 0 and timestamp - last_msg_time > 10:
                            logger.warning("Pixhawk已%.0f秒未收到消息，检查飞控连接", timestamp - last_msg_time)
                            last_msg_time = timestamp  # 防止重复日志
                        continue

                    msg_type = msg.get_type()
                    msg_count += 1
                    last_msg_time = timestamp
                    if msg_count <= 5 or msg_count % 100 == 0:
                        logger.info("Pixhawk收到消息 #%d: %s", msg_count, msg_type)

                    data = self._parse_message(msg)

                    # 定期发送心跳+请求数据流（保持PX4持续输出）
                    if timestamp - last_request > 5:
                        try:
                            self.mav.mav.heartbeat_send(
                                mavutil.mavlink.MAV_TYPE_ONBOARD_CONTROLLER,
                                mavutil.mavlink.MAV_AUTOPILOT_INVALID,
                                0, 0, 0
                            )
                            self.mav.mav.request_data_stream_send(
                                self.mav.target_system,
                                self.mav.target_component,
                                mavutil.mavlink.MAV_DATA_STREAM_ALL,
                                10, 1
                            )
                            logger.debug("已发送定期心跳+数据流请求")
                        except Exception as e:
                            logger.warning("定期心跳发送失败: %s", e)
                        last_request = timestamp

                if data:
                    payload = {
                        "type": "pixhawk",
                        "timestamp": timestamp,
                        "data": data
                    }

                    # 优先更新Web共享状态（确保即使发送/保存失败，Web也能显示）
                    shared_state.set_data("pixhawk", payload)

                    # 更新后端聚合数据
                    self._update_backend_data(data)

                    # 发送到后端
                    self.sender.send_json(payload)

                    # 保存到本地
                    self.data_manager.save_pixhawk(timestamp, data)

            except Exception as e:
                logger.error("Pixhawk循环异常: %s", e)
                time.sleep(0.5)

    def start(self):
        """启动Pixhawk读取线程"""
        self.running.set()
        self.thread = threading.Thread(target=self._read_loop, daemon=True)
        self.thread.start()
        mode_str = "模拟" if self.simulation_mode else "硬件"
        logger.info("Pixhawk读取线程已启动 (%s模式)", mode_str)
        return True

    def stop(self):
        """停止Pixhawk读取"""
        self.running.clear()
        if self.thread and self.thread.is_alive():
            self.thread.join(timeout=3)
        if self.mav:
            try:
                self.mav.close()
            except:
                pass
            self.mav = None
        logger.info("Pixhawk读取已停止")
