"""
线程安全的数据共享模块 - 供Web服务器读取最新数据
"""
import threading
import time


class SharedState:
    """线程安全的数据共享状态"""

    def __init__(self):
        self._lock = threading.Lock()
        self._latest_frame = None
        self._latest_data = {
            "dht11": None,
            "pixhawk": None,
            "radar": None,
            "heartbeat": None
        }
        # 后端聚合数据（供 /api/v1 接口使用）
        self._backend_data = {
            "drone_id": "DRONE_001",
            "timestamp": None,
            "longitude": None,
            "latitude": None,
            "altitude": None,
            "signal_strength": None,
            "control_mode": None,
            "battery": None,
            "status": None,
            "max_flight_time": 45,
            "drop_module_status": None,
            "drop_remain_num": None,
            "return_home_status": None,
            "patrol_status": None,
            "task_preload_status": None,
        }

    def set_frame(self, frame_bytes):
        """设置最新视频帧"""
        with self._lock:
            self._latest_frame = frame_bytes

    def get_frame(self):
        """获取最新视频帧"""
        with self._lock:
            return self._latest_frame

    def set_data(self, key, data):
        """设置最新传感器数据"""
        with self._lock:
            self._latest_data[key] = data

    def get_data(self):
        """获取所有最新传感器数据"""
        with self._lock:
            return dict(self._latest_data)

    def update_backend_data(self, **kwargs):
        """更新后端聚合数据字段"""
        with self._lock:
            self._backend_data.update(kwargs)
            self._backend_data["timestamp"] = time.time()

    def get_backend_data(self):
        """获取后端聚合数据副本"""
        with self._lock:
            return dict(self._backend_data)


# 全局共享实例
shared_state = SharedState()
