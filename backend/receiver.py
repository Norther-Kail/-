#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
后端接收程序 - 接收树莓派发送的多传感器数据
==============================================
在局域网内的电脑(PC/服务器)上运行此程序

功能:
- 接收并显示摄像头视频流
- 接收DHT11温湿度数据
- 接收Pixhawk飞控数据
- 接收雷达数据
- 接收心跳包

使用方法:
    python receiver.py

按 'q' 退出视频显示窗口
"""
import socket
import struct
import json
import threading
import time
import sys
import os

import numpy as np
try:
    import cv2
    CV2_AVAILABLE = True
except ImportError:
    print("警告: OpenCV未安装，视频流无法显示。安装: pip install opencv-python")
    CV2_AVAILABLE = False

# ============================================================
# 配置 - 与树莓派端对应
# ============================================================
# 接收模式: "any"(任何来源), "multicast"(仅组播)
# 如果树莓派使用broadcast模式，这里用"any"
# 如果树莓派使用multicast模式，这里用"multicast"
RECEIVE_MODE = "any"

# 组播地址（树莓派使用multicast模式时必须一致）
MULTICAST_GROUP = "239.255.0.1"

# 监听IP (0.0.0.0表示所有网卡)
LISTEN_IP = "0.0.0.0"

# 各模块端口 (必须与树莓派config.py中的端口一致)
CAMERA_PORT = 5000
DHT11_PORT = 5001
PIXHAWK_PORT = 5002
RADAR_PORT = 5003
HEARTBEAT_PORT = 5004

# 视频显示窗口名称
WINDOW_NAME = "RaspberryPi Camera"


# ============================================================
# 视频帧重组器
# ============================================================
class FrameReassembler:
    """重组分片的视频帧"""

    def __init__(self):
        self.frame_packets = {}  # {frame_seq: {packet_idx: data}}
        self.frame_total = {}    # {frame_seq: total_packets}
        self.frame_last_time = {}  # 用于超时清理
        self.lock = threading.Lock()

    def add_packet(self, frame_seq, total_packets, packet_idx, data):
        """添加一个数据包"""
        with self.lock:
            if frame_seq not in self.frame_packets:
                self.frame_packets[frame_seq] = {}
                self.frame_total[frame_seq] = total_packets
                self.frame_last_time[frame_seq] = time.time()

            self.frame_packets[frame_seq][packet_idx] = data
            self.frame_last_time[frame_seq] = time.time()

            # 检查帧是否完整
            if len(self.frame_packets[frame_seq]) == total_packets:
                # 重组帧
                frame_data = b"".join(
                    self.frame_packets[frame_seq][i]
                    for i in range(total_packets)
                )
                # 清理
                del self.frame_packets[frame_seq]
                del self.frame_total[frame_seq]
                del self.frame_last_time[frame_seq]
                return frame_data

            # 清理过期帧 (>2秒)
            now = time.time()
            old_frames = [
                seq for seq, t in self.frame_last_time.items()
                if now - t > 2.0
            ]
            for seq in old_frames:
                del self.frame_packets[seq]
                del self.frame_total[seq]
                del self.frame_last_time[seq]

            return None


# ============================================================
# 接收器
# ============================================================
class DataReceiver:
    """数据接收器"""

    def __init__(self):
        self.frame_reassembler = FrameReassembler()
        self.current_frame = None
        self.frame_lock = threading.Lock()
        self.threads = []
        self.running = True
        self.stats = {
            "camera_fps": 0,
            "dht11_count": 0,
            "pixhawk_count": 0,
            "radar_count": 0,
            "heartbeat_count": 0
        }
        self.last_stats_time = time.time()

    def _create_socket(self, port):
        """创建UDP socket，支持组播"""
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind((LISTEN_IP, port))

        # 组播模式: 加入组播组
        if RECEIVE_MODE == "multicast":
            try:
                mreq = struct.pack("4sl", socket.inet_aton(MULTICAST_GROUP), socket.INADDR_ANY)
                sock.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP, mreq)
                print(f"[组播] 已加入组播组 {MULTICAST_GROUP}:{port}")
            except Exception as e:
                print(f"[组播] 加入组播组失败: {e}")

        sock.settimeout(1.0)
        return sock

    def _camera_receiver(self):
        """摄像头视频流接收"""
        sock = self._create_socket(CAMERA_PORT)
        print(f"[摄像头] 监听 {LISTEN_IP}:{CAMERA_PORT}")

        frame_count = 0
        last_fps_time = time.time()

        while self.running:
            try:
                data, addr = sock.recvfrom(2048)
                if len(data) < 10:
                    continue

                # 解析包头: [帧序号:4][总包数:2][当前包:2][数据长度:2]
                header = struct.unpack('>IHHH', data[:10])
                frame_seq, total_packets, packet_idx, data_len = header
                payload = data[10:10 + data_len]

                frame_data = self.frame_reassembler.add_packet(
                    frame_seq, total_packets, packet_idx, payload
                )

                if frame_data:
                    with self.frame_lock:
                        self.current_frame = frame_data
                    frame_count += 1

                # 计算FPS
                now = time.time()
                if now - last_fps_time >= 1.0:
                    self.stats["camera_fps"] = frame_count
                    frame_count = 0
                    last_fps_time = now

            except socket.timeout:
                continue
            except Exception as e:
                print(f"[摄像头] 接收异常: {e}")

        sock.close()

    def _json_receiver(self, port, name, stat_key):
        """通用JSON数据接收"""
        sock = self._create_socket(port)
        print(f"[{name}] 监听 {LISTEN_IP}:{port}")

        while self.running:
            try:
                data, addr = sock.recvfrom(4096)
                try:
                    msg = json.loads(data.decode('utf-8'))
                    self.stats[stat_key] += 1

                    # 打印关键数据
                    if name == "DHT11":
                        temp = msg.get("temperature", "N/A")
                        hum = msg.get("humidity", "N/A")
                        print(f"[DHT11] 温度: {temp}°C, 湿度: {hum}%")

                    elif name == "Pixhawk":
                        d = msg.get("data", {})
                        mtype = d.get("msg_type", "N/A")
                        if mtype == "ATTITUDE":
                            print(f"[Pixhawk] 姿态: roll={d.get('roll')} pitch={d.get('pitch')} yaw={d.get('yaw')}")
                        elif mtype == "GLOBAL_POSITION_INT":
                            print(f"[Pixhawk] GPS: lat={d.get('lat'):.6f} lon={d.get('lon'):.6f} alt={d.get('alt')}m")
                        else:
                            print(f"[Pixhawk] {mtype}: {json.dumps(d, ensure_ascii=False)[:100]}")

                    elif name == "雷达":
                        d = msg.get("data", {})
                        print(f"[雷达] {json.dumps(d, ensure_ascii=False)}")

                    elif name == "心跳":
                        print(f"[心跳] 系统: {msg.get('system')}, CPU: {msg.get('cpu_percent')}%, MEM: {msg.get('mem_percent')}%")

                except json.JSONDecodeError:
                    pass

            except socket.timeout:
                continue
            except Exception as e:
                print(f"[{name}] 接收异常: {e}")

        sock.close()

    def _display_loop(self):
        """显示视频流"""
        if not CV2_AVAILABLE:
            return

        print("[显示] 视频显示线程已启动，按 'q' 退出")

        while self.running:
            with self.frame_lock:
                frame_data = self.current_frame
                self.current_frame = None

            if frame_data:
                try:
                    nparr = np.frombuffer(frame_data, np.uint8)
                    frame = cv2.imdecode(nparr, cv2.IMREAD_COLOR)
                    if frame is not None:
                        # 叠加信息
                        info = f"FPS: {self.stats['camera_fps']}"
                        cv2.putText(frame, info, (10, 30),
                                   cv2.FONT_HERSHEY_SIMPLEX, 1, (0, 255, 0), 2)
                        cv2.imshow(WINDOW_NAME, frame)
                except Exception as e:
                    print(f"[显示] 解码失败: {e}")

            if cv2.waitKey(1) & 0xFF == ord('q'):
                print("[显示] 用户按下q键")
                self.running = False
                break

            time.sleep(0.01)

        cv2.destroyAllWindows()

    def _stats_printer(self):
        """定期打印统计信息"""
        while self.running:
            time.sleep(10)
            print("\n===== 统计 =====")
            print(f"摄像头FPS: {self.stats['camera_fps']}")
            print(f"DHT11包数: {self.stats['dht11_count']}")
            print(f"Pixhawk包数: {self.stats['pixhawk_count']}")
            print(f"雷达包数: {self.stats['radar_count']}")
            print(f"心跳包数: {self.stats['heartbeat_count']}")
            print("================\n")

    def run(self):
        """启动所有接收线程"""
        print("=" * 60)
        print("树莓派多传感器数据接收程序")
        print("=" * 60)
        print(f"监听地址: {LISTEN_IP}")
        print("按 Ctrl+C 退出\n")

        # 启动接收线程
        self.threads.append(threading.Thread(target=self._camera_receiver, daemon=True))
        self.threads.append(threading.Thread(target=self._json_receiver, args=(DHT11_PORT, "DHT11", "dht11_count"), daemon=True))
        self.threads.append(threading.Thread(target=self._json_receiver, args=(PIXHAWK_PORT, "Pixhawk", "pixhawk_count"), daemon=True))
        self.threads.append(threading.Thread(target=self._json_receiver, args=(RADAR_PORT, "雷达", "radar_count"), daemon=True))
        self.threads.append(threading.Thread(target=self._json_receiver, args=(HEARTBEAT_PORT, "心跳", "heartbeat_count"), daemon=True))

        for t in self.threads:
            t.start()

        # 显示线程
        if CV2_AVAILABLE:
            display_thread = threading.Thread(target=self._display_loop, daemon=True)
            display_thread.start()

        # 统计线程
        stats_thread = threading.Thread(target=self._stats_printer, daemon=True)
        stats_thread.start()

        # 主循环
        try:
            while self.running:
                time.sleep(1)
        except KeyboardInterrupt:
            print("\n用户中断")
            self.running = False

        print("正在关闭接收器...")
        for t in self.threads:
            t.join(timeout=2)
        print("接收器已关闭")


if __name__ == "__main__":
    receiver = DataReceiver()
    receiver.run()
