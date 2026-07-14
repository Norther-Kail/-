"""
摄像头视频流模块 - 通过UDP发送MJPEG视频流
摄像头数据不保存到本地
"""
import cv2
import logging
import threading
import time
import struct
from modules.shared_state import shared_state

logger = logging.getLogger(__name__)


class CameraStream:
    """摄像头视频流发送器"""

    def __init__(self, device, width, height, fps, jpeg_quality,
                 network_sender, running_flag):
        self.device = device
        self.width = width
        self.height = height
        self.fps = fps
        self.jpeg_quality = jpeg_quality
        self.sender = network_sender
        self.running = running_flag
        self.cap = None
        self.frame_seq = 0
        self.thread = None

    def _init_camera(self):
        """初始化摄像头"""
        try:
            self.cap = cv2.VideoCapture(self.device)
            self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.width)
            self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.height)
            self.cap.set(cv2.CAP_PROP_FPS, self.fps)

            if not self.cap.isOpened():
                logger.error(f"无法打开摄像头设备: {self.device}")
                return False

            logger.info(f"摄像头初始化成功: {self.device} "
                       f"({self.width}x{self.height}@{self.fps}fps)")
            return True
        except Exception as e:
            logger.error(f"摄像头初始化失败: {e}")
            return False

    def _encode_frame(self, frame):
        """编码帧为JPEG"""
        encode_params = [cv2.IMWRITE_JPEG_QUALITY, self.jpeg_quality]
        ret, buffer = cv2.imencode('.jpg', frame, encode_params)
        if ret:
            return buffer.tobytes()
        return None

    def _stream_loop(self):
        """视频流主循环"""
        frame_interval = 1.0 / self.fps
        next_time = time.time()

        while self.running.is_set():
            try:
                ret, frame = self.cap.read()
                if not ret:
                    logger.warning("摄像头读取失败，尝试重新初始化")
                    time.sleep(1)
                    self._init_camera()
                    continue

                # 编码并发送
                frame_bytes = self._encode_frame(frame)
                if frame_bytes:
                    self.sender.send_frame(frame_bytes, self.frame_seq)
                    self.frame_seq = (self.frame_seq + 1) & 0xFFFFFFFF
                    # 同时保存到共享状态供Web服务器读取
                    shared_state.set_frame(frame_bytes)

                # 控制帧率
                next_time += frame_interval
                sleep_time = next_time - time.time()
                if sleep_time > 0:
                    time.sleep(sleep_time)
                else:
                    next_time = time.time()

            except Exception as e:
                logger.error(f"视频流循环异常: {e}")
                time.sleep(0.5)

    def start(self):
        """启动视频流线程"""
        if not self._init_camera():
            return False

        self.running.set()
        self.thread = threading.Thread(target=self._stream_loop, daemon=True)
        self.thread.start()
        logger.info("摄像头视频流线程已启动")
        return True

    def stop(self):
        """停止视频流"""
        self.running.clear()
        if self.thread and self.thread.is_alive():
            self.thread.join(timeout=3)
        if self.cap:
            self.cap.release()
            self.cap = None
        logger.info("摄像头视频流已停止")
