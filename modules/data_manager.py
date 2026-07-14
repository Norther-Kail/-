"""
数据管理模块 - 负责数据的本地保存
摄像头和WH-269数据不保存，其余数据保存到文件
"""
import os
import json
import csv
import logging
import time
import glob
from datetime import datetime, timedelta

logger = logging.getLogger(__name__)


class DataManager:
    """数据管理器 - 保存传感器数据到本地文件"""

    def __init__(self, save_dir, retention_days=30):
        self.save_dir = save_dir
        self.retention_days = retention_days
        self._ensure_dir()
        self.csv_files = {}
        self.csv_writers = {}

    def _ensure_dir(self):
        """确保保存目录存在"""
        os.makedirs(self.save_dir, exist_ok=True)
        os.makedirs(os.path.join(self.save_dir, "dht11"), exist_ok=True)
        os.makedirs(os.path.join(self.save_dir, "pixhawk"), exist_ok=True)
        os.makedirs(os.path.join(self.save_dir, "radar"), exist_ok=True)
        logger.info(f"数据保存目录: {self.save_dir}")

    def _get_daily_filename(self, subdir, prefix):
        """获取按日期的文件名"""
        date_str = datetime.now().strftime("%Y%m%d")
        sub_path = os.path.join(self.save_dir, subdir)
        os.makedirs(sub_path, exist_ok=True)
        return os.path.join(sub_path, f"{prefix}_{date_str}.csv")

    def _get_csv_writer(self, subdir, prefix, fieldnames):
        """获取CSV写入器（按天创建新文件）"""
        filename = self._get_daily_filename(subdir, prefix)
        key = f"{subdir}/{prefix}"

        # 如果日期变了，需要重新创建文件
        if key in self.csv_files:
            current_file = self.csv_files[key].name
            if current_file != filename:
                self.csv_files[key].close()
                del self.csv_files[key]
                del self.csv_writers[key]

        if key not in self.csv_files:
            file_exists = os.path.exists(filename)
            f = open(filename, 'a', newline='', encoding='utf-8')
            self.csv_files[key] = f
            # extrasaction='ignore' 忽略row中不在fieldnames的字段，避免报错
            writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction='ignore')
            if not file_exists or os.path.getsize(filename) == 0:
                writer.writeheader()
            self.csv_writers[key] = writer
            logger.debug(f"CSV文件打开: {filename}")

        return self.csv_writers[key]

    def save_dht11(self, timestamp, temperature, humidity):
        """保存DHT11温湿度数据"""
        try:
            writer = self._get_csv_writer(
                "dht11", "dht11",
                ["timestamp", "datetime", "temperature", "humidity"]
            )
            writer.writerow({
                "timestamp": timestamp,
                "datetime": datetime.fromtimestamp(timestamp).strftime("%Y-%m-%d %H:%M:%S"),
                "temperature": temperature,
                "humidity": humidity
            })
            self.csv_files["dht11/dht11"].flush()
        except Exception as e:
            logger.error(f"保存DHT11数据失败: {e}")

    def save_pixhawk(self, timestamp, data_dict):
        """保存Pixhawk数据 - 按消息类型分文件，避免字段不匹配"""
        try:
            msg_type = data_dict.get("msg_type", "UNKNOWN")
            base_fields = ["timestamp", "datetime"]
            all_fields = base_fields + list(data_dict.keys())

            row = {
                "timestamp": timestamp,
                "datetime": datetime.fromtimestamp(timestamp).strftime("%Y-%m-%d %H:%M:%S")
            }
            row.update(data_dict)

            # 按消息类型分文件，例如 pixhawk_ATTITUDE_20260712.csv
            prefix = f"pixhawk_{msg_type}"
            writer = self._get_csv_writer("pixhawk", prefix, all_fields)
            writer.writerow(row)
            self.csv_files[f"pixhawk/{prefix}"].flush()
        except Exception as e:
            logger.error(f"保存Pixhawk数据失败: {e}")

    def save_radar(self, timestamp, data_dict):
        """保存雷达数据"""
        try:
            base_fields = ["timestamp", "datetime"]
            all_fields = base_fields + list(data_dict.keys())

            row = {
                "timestamp": timestamp,
                "datetime": datetime.fromtimestamp(timestamp).strftime("%Y-%m-%d %H:%M:%S")
            }
            row.update(data_dict)

            writer = self._get_csv_writer("radar", "radar", all_fields)
            writer.writerow(row)
            self.csv_files["radar/radar"].flush()
        except Exception as e:
            logger.error(f"保存雷达数据失败: {e}")

    def cleanup_old_files(self):
        """清理过期文件"""
        try:
            cutoff = datetime.now() - timedelta(days=self.retention_days)
            for subdir in ["dht11", "pixhawk", "radar"]:
                pattern = os.path.join(self.save_dir, subdir, "*.csv")
                for filepath in glob.glob(pattern):
                    mtime = datetime.fromtimestamp(os.path.getmtime(filepath))
                    if mtime < cutoff:
                        os.remove(filepath)
                        logger.info(f"删除过期文件: {filepath}")
        except Exception as e:
            logger.error(f"清理旧文件失败: {e}")

    def close(self):
        """关闭所有打开的文件"""
        for key, f in self.csv_files.items():
            try:
                f.close()
                logger.info(f"关闭文件: {key}")
            except Exception as e:
                logger.error(f"关闭文件失败 {key}: {e}")
        self.csv_files.clear()
        self.csv_writers.clear()
