"""
HTTP上传模块 - 定期向后端POST设备数据
后端接口: POST http://BACKEND_IP:8080/api/v1/device/upload
"""
import logging
import threading
import time
import json
import urllib.request
import urllib.error

from modules.shared_state import shared_state

logger = logging.getLogger(__name__)


class HttpUploader:
    """HTTP数据上传器 - 向后端REST接口上报设备数据"""

    def __init__(self, backend_ip, backend_port, upload_interval, running_flag):
        self.backend_url = f"http://{backend_ip}:{backend_port}/api/v1/device/upload"
        self.upload_interval = upload_interval
        self.running = running_flag
        self.thread = None

    def _upload_loop(self):
        """上传主循环"""
        while self.running.is_set():
            try:
                self._do_upload()
            except Exception as e:
                logger.error("HTTP上传异常: %s", e)
            time.sleep(self.upload_interval)

    def _do_upload(self):
        """执行一次上传——分两次POST：drone + sensor"""
        backend = shared_state.get_backend_data()
        dht = shared_state.get_data().get("dht11") or {}
        radar = shared_state.get_data().get("radar") or {}
        radar_data = radar.get("data") or {}
        ts = backend.get("timestamp") or time.time()
        drone_id = backend.get("drone_id", "DRONE_001")

        # === 1) 上传无人机数据 type="drone" ===
        drone_payload = {
            "type": "drone",
            "id": None,
            "droneId": drone_id,
            "timestamp": ts,
            "status": backend.get("status"),
            "signalStatus": backend.get("signal_strength"),
            "controlMode": backend.get("control_mode"),
            "maxFlightTime": backend.get("max_flight_time", 45),
            "dropModuleStatus": backend.get("drop_module_status"),
            "dropRemainNum": backend.get("drop_remain_num"),
            "returnHomeStatus": backend.get("return_home_status"),
            "patrolStatus": backend.get("patrol_status"),
            "taskPreloadStatus": backend.get("task_preload_status"),
            "battery": backend.get("battery"),
            "longitude": backend.get("longitude"),
            "latitude": backend.get("latitude"),
            "altitude": backend.get("altitude"),
        }
        self._send_post(drone_payload, "drone")

        # === 2) 上传传感器数据 type="sensor" ===
        sensor_payload = {
            "type": "sensor",
            "id": None,
            "droneId": drone_id,
            "timestamp": ts,
            "co2": None,
            "o2": None,
            "co": None,
            "h2s": None,
            "ch4": None,
            "longitude": backend.get("longitude"),
            "latitude": backend.get("latitude"),
            "altitude": backend.get("altitude"),
            "signalStrength": backend.get("signal_strength"),
            "controlMode": backend.get("control_mode"),
            # DHT11 + 雷达
            "temperature": dht.get("temperature"),
            "humidity": dht.get("humidity"),
            "radarAngle": radar_data.get("angle"),
            "radarDistance": radar_data.get("distance"),
        }
        self._send_post(sensor_payload, "sensor")

    def _send_post(self, payload, label):
        """发送单次POST并记录日志"""
        data = json.dumps(payload, ensure_ascii=False, default=str).encode('utf-8')
        logger.debug("HTTP上传[%s]请求体: %s", label, data.decode('utf-8'))

        req = urllib.request.Request(
            self.backend_url,
            data=data,
            headers={
                'Content-Type': 'application/json; charset=utf-8',
                'Accept': 'application/json'
            },
            method='POST'
        )

        try:
            with urllib.request.urlopen(req, timeout=5) as resp:
                resp_body = resp.read().decode('utf-8')
                logger.info("HTTP上传[%s]成功 [%d]: %s", label, resp.status, resp_body)
        except urllib.error.HTTPError as e:
            try:
                err_body = e.read().decode('utf-8')
            except Exception:
                err_body = "(无法读取错误响应)"
            logger.warning("HTTP上传[%s]失败 [%d]: %s | 响应: %s | 请求体: %s",
                           label, e.code, e.reason, err_body, data.decode('utf-8'))
        except urllib.error.URLError as e:
            logger.warning("HTTP上传[%s]连接失败: %s", label, e.reason)

    def start(self):
        """启动上传线程"""
        self.running.set()
        self.thread = threading.Thread(target=self._upload_loop, daemon=True)
        self.thread.start()
        logger.info("HTTP上传线程已启动: %s (间隔: %.1f秒)", self.backend_url, self.upload_interval)

    def stop(self):
        """停止上传"""
        self.running.clear()
        if self.thread and self.thread.is_alive():
            self.thread.join(timeout=3)
        logger.info("HTTP上传已停止")
