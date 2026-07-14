"""
网络发送模块 - 通过UDP发送数据到局域网
支持单播(unicast)、广播(broadcast)、组播(multicast)三种模式
"""
import socket
import json
import struct
import logging
import time

logger = logging.getLogger(__name__)


class NetworkSender:
    """UDP网络数据发送器 - 支持单播/广播/组播"""

    def __init__(self, port, send_mode="unicast", backend_ip="127.0.0.1",
                 broadcast_ip="255.255.255.255", multicast_group="239.255.0.1"):
        self.port = port
        self.send_mode = send_mode
        self.backend_ip = backend_ip
        self.broadcast_ip = broadcast_ip
        self.multicast_group = multicast_group
        self.sock = None
        self._dest_ip = self._get_dest_ip()
        self._init_socket()

    def _get_dest_ip(self):
        """根据发送模式获取目标IP"""
        if self.send_mode == "broadcast":
            return self.broadcast_ip
        elif self.send_mode == "multicast":
            return self.multicast_group
        else:
            return self.backend_ip

    def _init_socket(self):
        """初始化UDP socket"""
        try:
            self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            # 允许发送广播包
            self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            # 设置TTL，让组播包能跨网段（如果需要）
            if self.send_mode == "multicast":
                self.sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 2)
            self.sock.settimeout(2.0)
            logger.info(f"UDP [{self.send_mode}] 初始化成功，目标: {self._dest_ip}:{self.port}")
        except Exception as e:
            logger.error(f"UDP socket初始化失败: {e}")
            self.sock = None

    def _send(self, data_bytes):
        """底层发送方法"""
        if self.sock is None:
            self._init_socket()
            if self.sock is None:
                return False
        try:
            self.sock.sendto(data_bytes, (self._dest_ip, self.port))
            return True
        except Exception as e:
            logger.error(f"发送失败: {e}")
            return False

    def send_json(self, data_dict):
        """发送JSON格式数据"""
        try:
            payload = json.dumps(data_dict, ensure_ascii=False).encode('utf-8')
            return self._send(payload)
        except Exception as e:
            logger.error(f"发送JSON数据失败: {e}")
            return False

    def send_bytes(self, data_bytes):
        """发送二进制数据"""
        return self._send(data_bytes)

    def send_frame(self, frame_bytes, frame_seq):
        """发送视频帧（带分片支持）"""
        if self.sock is None:
            return False

        try:
            # 每包最大字节数（UDP建议不超过1472字节，留一些余量）
            MAX_PACKET_SIZE = 1400

            total_size = len(frame_bytes)
            total_packets = (total_size + MAX_PACKET_SIZE - 1) // MAX_PACKET_SIZE

            for i in range(total_packets):
                start = i * MAX_PACKET_SIZE
                end = min(start + MAX_PACKET_SIZE, total_size)
                chunk = frame_bytes[start:end]

                # 包头: [帧序号:4字节][总包数:2字节][当前包序号:2字节][数据长度:2字节]
                header = struct.pack('>IHHH', frame_seq, total_packets, i, len(chunk))
                packet = header + chunk
                self._send(packet)
                time.sleep(0.001)  # 微小延迟避免网络拥塞

            return True
        except Exception as e:
            logger.error(f"发送视频帧失败: {e}")
            return False

    def close(self):
        """关闭socket"""
        if self.sock:
            self.sock.close()
            self.sock = None
            logger.info("UDP socket已关闭")
