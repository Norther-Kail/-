"""
Web服务器模块 - 基于Python标准库http.server (多线程)
功能:
- /         -> HTML监控页面
- /video    -> MJPEG视频流
- /api/data -> JSON实时传感器数据

浏览器访问: http://树莓派IP:8080
"""
import json
import logging
import threading
import time
from http.server import HTTPServer, BaseHTTPRequestHandler
from socketserver import ThreadingMixIn

from modules.shared_state import shared_state

logger = logging.getLogger(__name__)

# ============================================================
# HTML页面
# ============================================================
HTML_PAGE = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>树莓派传感器监控</title>
<style>
* { margin: 0; padding: 0; box-sizing: border-box; }
body {
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
    background: #0f172a;
    color: #e2e8f0;
    padding: 20px;
}
.header {
    text-align: center;
    margin-bottom: 20px;
}
.header h1 { font-size: 24px; color: #38bdf8; }
.header p { color: #94a3b8; font-size: 14px; margin-top: 5px; }
.container {
    max-width: 1200px;
    margin: 0 auto;
    display: grid;
    grid-template-columns: 2fr 1fr;
    gap: 20px;
}
@media (max-width: 900px) {
    .container { grid-template-columns: 1fr; }
}
.card {
    background: #1e293b;
    border-radius: 12px;
    padding: 16px;
    border: 1px solid #334155;
}
.card h2 {
    font-size: 16px;
    color: #38bdf8;
    margin-bottom: 12px;
    display: flex;
    align-items: center;
    gap: 8px;
}
.video-wrap {
    width: 100%;
    border-radius: 8px;
    overflow: hidden;
    background: #000;
    aspect-ratio: 4/3;
    display: flex;
    align-items: center;
    justify-content: center;
}
.video-wrap img {
    width: 100%;
    height: 100%;
    object-fit: contain;
}
.video-placeholder {
    color: #64748b;
    font-size: 14px;
}
.data-row {
    display: flex;
    justify-content: space-between;
    padding: 8px 0;
    border-bottom: 1px solid #334155;
    font-size: 14px;
}
.data-row:last-child { border-bottom: none; }
.data-label { color: #94a3b8; }
.data-value { color: #f8fafc; font-weight: 600; }
.status-dot {
    width: 8px;
    height: 8px;
    border-radius: 50%;
    background: #22c55e;
    display: inline-block;
    animation: pulse 2s infinite;
}
@keyframes pulse {
    0%, 100% { opacity: 1; }
    50% { opacity: 0.4; }
}
.timestamp {
    text-align: center;
    color: #64748b;
    font-size: 12px;
    margin-top: 10px;
}
.grid-2 {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 12px;
}
</style>
</head>
<body>
<div class="header">
    <h1>树莓派多传感器监控</h1>
    <p>实时视频流与传感器数据</p>
</div>
<div class="container">
    <div>
        <div class="card">
            <h2><span class="status-dot"></span> 摄像头视频流</h2>
            <div class="video-wrap">
                <img id="video" src="/video" alt="视频流加载中...">
            </div>
            <div class="timestamp" id="video-status">等待视频流...</div>
        </div>
        <div class="card" style="margin-top: 16px;">
            <h2>原始JSON数据</h2>
            <pre id="json-raw" style="background:#0f172a;color:#e2e8f0;padding:12px;border-radius:8px;font-size:12px;max-height:400px;overflow:auto;white-space:pre-wrap;word-break:break-all;">等待数据...</pre>
            <div class="timestamp" id="json-time">--</div>
        </div>
    </div>
    <div>
        <div class="card">
            <h2>DHT11 温湿度</h2>
            <div class="data-row">
                <span class="data-label">温度</span>
                <span class="data-value" id="dht11-temp">--</span>
            </div>
            <div class="data-row">
                <span class="data-label">湿度</span>
                <span class="data-value" id="dht11-hum">--</span>
            </div>
            <div class="timestamp" id="dht11-time">--</div>
        </div>
        <div class="card" style="margin-top: 16px;">
            <h2>Pixhawk 飞控</h2>
            <div class="data-row">
                <span class="data-label">消息类型</span>
                <span class="data-value" id="px-type">--</span>
            </div>
            <div class="data-row">
                <span class="data-label">姿态(欧拉角)</span>
                <span class="data-value" id="px-att">--</span>
            </div>
            <div class="data-row">
                <span class="data-label">姿态(四元数)</span>
                <span class="data-value" id="px-quat">--</span>
            </div>
            <div class="data-row">
                <span class="data-label">IMU</span>
                <span class="data-value" id="px-imu">--</span>
            </div>
            <div class="data-row">
                <span class="data-label">GPS</span>
                <span class="data-value" id="px-gps">--</span>
            </div>
            <div class="data-row">
                <span class="data-label">本地NED</span>
                <span class="data-value" id="px-ned">--</span>
            </div>
            <div class="data-row">
                <span class="data-label">高度/空速</span>
                <span class="data-value" id="px-hud">--</span>
            </div>
            <div class="data-row">
                <span class="data-label">电池</span>
                <span class="data-value" id="px-bat">--</span>
            </div>
            <div class="data-row">
                <span class="data-label">遥控</span>
                <span class="data-value" id="px-rc">--</span>
            </div>
            <div class="data-row">
                <span class="data-label">舵机</span>
                <span class="data-value" id="px-servo">--</span>
            </div>
            <div class="data-row">
                <span class="data-label">航点</span>
                <span class="data-value" id="px-mission">--</span>
            </div>
            <div class="data-row">
                <span class="data-label">系统状态</span>
                <span class="data-value" id="px-sys">--</span>
            </div>
            <div class="data-row">
                <span class="data-label">告警日志</span>
                <span class="data-value" id="px-text" style="font-size:12px;max-width:200px;word-break:break-all;text-align:right;">--</span>
            </div>
            <div class="timestamp" id="px-time">--</div>
        </div>
        <div class="card" style="margin-top: 16px;">
            <h2>雷达</h2>
            <div class="data-row">
                <span class="data-label">距离</span>
                <span class="data-value" id="radar-dist">--</span>
            </div>
            <div class="data-row">
                <span class="data-label">角度</span>
                <span class="data-value" id="radar-angle">--</span>
            </div>
            <div class="data-row">
                <span class="data-label">原始数据</span>
                <span class="data-value" id="radar-raw" style="font-size:12px;max-width:200px;word-break:break-all;text-align:right;">--</span>
            </div>
            <div class="timestamp" id="radar-time">--</div>
        </div>
        <div class="card" style="margin-top: 16px;">
            <h2>系统状态</h2>
            <div class="grid-2">
                <div class="data-row" style="flex-direction: column; gap: 4px;">
                    <span class="data-label">CPU</span>
                    <span class="data-value" id="sys-cpu">--</span>
                </div>
                <div class="data-row" style="flex-direction: column; gap: 4px;">
                    <span class="data-label">内存</span>
                    <span class="data-value" id="sys-mem">--</span>
                </div>
            </div>
            <div class="timestamp" id="sys-time">--</div>
        </div>
    </div>
</div>
<script>
function fmtTime(ts) {
    if (!ts) return '--';
    const d = new Date(ts * 1000);
    return d.toLocaleTimeString('zh-CN');
}
function fmtNum(v, unit) {
    if (v === null || v === undefined) return '--';
    return v.toFixed ? v.toFixed(2) + (unit || '') : v + (unit || '');
}
// Pixhawk 各消息类型缓存（保留上次收到的值）
const pxCache = {};

async function fetchData() {
    try {
        const res = await fetch('/api/data');
        const data = await res.json();
        updateUI(data);
    } catch (e) {
        console.log('数据获取失败:', e);
    }
}
function updateUI(data) {
    // DHT11
    const dht = data.dht11;
    if (dht) {
        document.getElementById('dht11-temp').textContent = fmtNum(dht.temperature, ' °C');
        document.getElementById('dht11-hum').textContent = fmtNum(dht.humidity, ' %');
        document.getElementById('dht11-time').textContent = '更新: ' + fmtTime(dht.timestamp);
    }
    // Pixhawk - 按消息类型分类缓存并显示
    const pxPayload = data.pixhawk;
    const px = (pxPayload && typeof pxPayload === 'object') ? pxPayload.data : null;
    if (px && typeof px === 'object') {
        const mtype = px.msg_type || 'UNKNOWN';
        pxCache[mtype] = px;
        document.getElementById('px-type').textContent = mtype;

        // 1. 姿态(欧拉角) - ATTITUDE
        const att = pxCache['ATTITUDE'];
        document.getElementById('px-att').textContent = att
            ? `R:${fmtNum(att.roll)} P:${fmtNum(att.pitch)} Y:${fmtNum(att.yaw)}`
            : '--';

        // 2. 姿态(四元数) - ATTITUDE_QUATERNION
        const quat = pxCache['ATTITUDE_QUATERNION'];
        document.getElementById('px-quat').textContent = quat
            ? `q1:${fmtNum(quat.q1)} q2:${fmtNum(quat.q2)} q3:${fmtNum(quat.q3)} q4:${fmtNum(quat.q4)}`
            : '--';

        // 3. IMU - HIGHRES_IMU / SCALED_IMU2 / RAW_IMU
        const imu = pxCache['HIGHRES_IMU'] || pxCache['SCALED_IMU2'] || pxCache['RAW_IMU'];
        document.getElementById('px-imu').textContent = imu
            ? `acc:${fmtNum(imu.xacc)} ${fmtNum(imu.yacc)} ${fmtNum(imu.zacc)} | gyro:${fmtNum(imu.xgyro)} ${fmtNum(imu.ygyro)} ${fmtNum(imu.zgyro)}`
            : '--';

        // 4. GPS - GLOBAL_POSITION_INT / GPS_RAW_INT
        const gps = pxCache['GLOBAL_POSITION_INT'] || pxCache['GPS_RAW_INT'];
        document.getElementById('px-gps').textContent = gps
            ? `lat:${fmtNum(gps.lat)} lon:${fmtNum(gps.lon)} alt:${fmtNum(gps.alt)}m sat:${gps.satellites_visible || '--'}`
            : '--';

        // 5. 本地NED - LOCAL_POSITION_NED
        const ned = pxCache['LOCAL_POSITION_NED'];
        document.getElementById('px-ned').textContent = ned
            ? `x:${fmtNum(ned.x)} y:${fmtNum(ned.y)} z:${fmtNum(ned.z)} | vx:${fmtNum(ned.vx)} vy:${fmtNum(ned.vy)} vz:${fmtNum(ned.vz)}`
            : '--';

        // 6. 高度/空速 - VFR_HUD
        const hud = pxCache['VFR_HUD'];
        document.getElementById('px-hud').textContent = hud
            ? `alt:${fmtNum(hud.alt)}m spd:${fmtNum(hud.airspeed)}m/s hdg:${hud.heading || '--'} thr:${hud.throttle || '--'}%`
            : '--';

        // 7. 电池 - BATTERY_STATUS / SYS_STATUS
        const bat = pxCache['BATTERY_STATUS'];
        const sys = pxCache['SYS_STATUS'];
        let batText = '--';
        if (bat) {
            batText = `rem:${bat.battery_remaining || '--'}% temp:${bat.temperature || '--'}C`;
            if (bat.cell1 !== undefined) batText += ` cell:${bat.cell1}/${bat.cell2}/${bat.cell3}V`;
        } else if (sys && sys.voltage_battery !== undefined) {
            batText = `voltage:${fmtNum(sys.voltage_battery)}V rem:${sys.battery_remaining || '--'}%`;
        }
        document.getElementById('px-bat').textContent = batText;

        // 8. 遥控 - RC_CHANNELS_RAW
        const rc = pxCache['RC_CHANNELS_RAW'];
        document.getElementById('px-rc').textContent = rc
            ? `ch1:${rc.chan1_raw || '--'} ch2:${rc.chan2_raw || '--'} ch3:${rc.chan3_raw || '--'} ch4:${rc.chan4_raw || '--'} rssi:${rc.rssi || '--'}`
            : '--';

        // 9. 舵机 - SERVO_OUTPUT_RAW
        const servo = pxCache['SERVO_OUTPUT_RAW'];
        document.getElementById('px-servo').textContent = servo
            ? `s1:${servo.servo1_raw || '--'} s2:${servo.servo2_raw || '--'} s3:${servo.servo3_raw || '--'} s4:${servo.servo4_raw || '--'}`
            : '--';

        // 10. 航点 - MISSION_CURRENT / MISSION_ITEM
        const mission = pxCache['MISSION_CURRENT'];
        document.getElementById('px-mission').textContent = mission
            ? `seq:${mission.seq || '--'} / ${mission.total || '--'}`
            : '--';

        // 11. 系统状态 - HEARTBEAT / SYS_STATUS / HWSTATUS
        const hb = pxCache['HEARTBEAT'];
        const hw = pxCache['HWSTATUS'];
        let sysText = '--';
        if (hb) {
            sysText = `mode:${hb.custom_mode || '--'} status:${hb.system_status || '--'}`;
        }
        if (hw) {
            sysText += ` | Vcc:${hw.Vcc || '--'}mV I2Cerr:${hw.I2Cerr || '--'}`;
        }
        document.getElementById('px-sys').textContent = sysText;

        // 12. 告警日志 - STATUSTEXT
        const st = pxCache['STATUSTEXT'];
        document.getElementById('px-text').textContent = st ? (st.text || '--') : '--';

        document.getElementById('px-time').textContent = '更新: ' + fmtTime(pxPayload.timestamp);
    }
    // Radar - 智能查找距离/角度字段
    const radarPayload = data.radar;
    const radar = radarPayload ? radarPayload.data : null;
    if (radar) {
        // 距离：尝试多种字段名
        let dist = radar.distance;
        if (dist === undefined) dist = radar.dist;
        if (dist === undefined) dist = radar.range;
        if (dist === undefined) dist = radar.scan_distance;
        document.getElementById('radar-dist').textContent = dist !== undefined ? fmtNum(dist, radar.unit || '') : '--';

        // 角度：尝试多种字段名
        let angle = radar.angle;
        if (angle === undefined) angle = radar.scan_angle;
        if (angle === undefined) angle = radar.azimuth;
        document.getElementById('radar-angle').textContent = angle !== undefined ? fmtNum(angle, '°') : '--';

        // 原始数据摘要
        let raw = '';
        let count = 0;
        for (const [k, v] of Object.entries(radar)) {
            if (v === null || v === undefined) continue;
            if (typeof v === 'object') continue;
            raw += `${k}=${v.toFixed ? v.toFixed(2) : v}, `;
            if (++count >= 5) break;
        }
        document.getElementById('radar-raw').textContent = raw.slice(0, -2) || '--';

        document.getElementById('radar-time').textContent = '更新: ' + fmtTime(radarPayload.timestamp);
    }
    // System
    const hb = data.heartbeat;
    if (hb) {
        document.getElementById('sys-cpu').textContent = fmtNum(hb.cpu_percent, '%');
        document.getElementById('sys-mem').textContent = fmtNum(hb.mem_percent, '%');
        document.getElementById('sys-time').textContent = '更新: ' + fmtTime(hb.timestamp);
    }
    // Video status
    if (data.video_available) {
        document.getElementById('video-status').textContent = '视频流正常';
    }
    // 原始JSON显示
    document.getElementById('json-raw').textContent = JSON.stringify(data, null, 2);
    document.getElementById('json-time').textContent = '更新: ' + new Date().toLocaleTimeString('zh-CN');
}
setInterval(fetchData, 1000);
fetchData();
</script>
</body>
</html>
"""


# ============================================================
# HTTP请求处理器
# ============================================================
class RequestHandler(BaseHTTPRequestHandler):
    """自定义HTTP请求处理器"""

    def log_message(self, format, *args):
        # 减少日志噪音
        pass

    def do_GET(self):
        try:
            if self.path == '/' or self.path == '/index.html':
                self._send_html()
            elif self.path == '/video':
                self._send_mjpeg_stream()
            elif self.path == '/api/data':
                self._send_json_data()
            elif self.path.startswith('/api/v1/data/sensor/latest'):
                self._send_sensor_latest()
            elif self.path.startswith('/api/v1/data/drone/latest'):
                self._send_drone_latest()
            else:
                self._send_404()
        except Exception as e:
            logger.error("Web请求处理异常: %s", e)

    def _send_html(self):
        """发送HTML页面"""
        self.send_response(200)
        self.send_header('Content-Type', 'text/html; charset=utf-8')
        self.end_headers()
        self.wfile.write(HTML_PAGE.encode('utf-8'))

    def _send_json_data(self):
        """发送JSON传感器数据"""
        data = shared_state.get_data()
        data['video_available'] = shared_state.get_frame() is not None
        payload = json.dumps(data, ensure_ascii=False, default=str).encode('utf-8')

        self.send_response(200)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Cache-Control', 'no-cache')
        self.end_headers()
        self.wfile.write(payload)

    def _send_sensor_latest(self):
        """发送后端格式的最新传感器数据 /api/v1/data/sensor/latest"""
        from urllib.parse import urlparse, parse_qs
        query = parse_qs(urlparse(self.path).query)
        drone_id = query.get('droneId', ['DRONE_001'])[0]

        backend = shared_state.get_backend_data()

        response = {
            "code": 200,
            "message": "成功",
            "data": {
                "id": None,
                "droneId": drone_id,
                "timestamp": backend.get("timestamp") or time.time(),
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
            }
        }
        self._send_json_response(response)

    def _send_drone_latest(self):
        """发送后端格式的最新无人机状态 /api/v1/data/drone/latest"""
        from urllib.parse import urlparse, parse_qs
        query = parse_qs(urlparse(self.path).query)
        drone_id = query.get('droneId', ['DRONE_001'])[0]

        backend = shared_state.get_backend_data()

        response = {
            "code": 200,
            "message": "成功",
            "data": {
                "id": None,
                "droneId": drone_id,
                "timestamp": backend.get("timestamp") or time.time(),
                "status": backend.get("status"),
                "signalStatus": backend.get("signal_strength"),
                "controlMode": backend.get("control_mode"),
                "maxFlightTime": backend.get("max_flight_time"),
                "dropModuleStatus": backend.get("drop_module_status"),
                "dropRemainNum": backend.get("drop_remain_num"),
                "returnHomeStatus": backend.get("return_home_status"),
                "patrolStatus": backend.get("patrol_status"),
                "taskPreloadStatus": backend.get("task_preload_status"),
                "battery": backend.get("battery"),
            }
        }
        self._send_json_response(response)

    def _send_json_response(self, obj):
        """发送标准JSON响应"""
        payload = json.dumps(obj, ensure_ascii=False, default=str).encode('utf-8')
        self.send_response(200)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Cache-Control', 'no-cache')
        self.end_headers()
        self.wfile.write(payload)

    def _send_mjpeg_stream(self):
        """发送MJPEG视频流"""
        self.send_response(200)
        self.send_header('Content-Type', 'multipart/x-mixed-replace; boundary=frame')
        self.send_header('Cache-Control', 'no-cache')
        self.send_header('Connection', 'close')
        self.send_header('Access-Control-Allow-Origin', '*')
        self.end_headers()

        try:
            while True:
                frame = shared_state.get_frame()
                if frame:
                    boundary = b'--frame\r\n'
                    header = (b'Content-Type: image/jpeg\r\n'
                              b'Content-Length: ' + str(len(frame)).encode() + b'\r\n\r\n')
                    self.wfile.write(boundary + header + frame + b'\r\n')
                time.sleep(0.05)  # 约20fps
        except (BrokenPipeError, ConnectionResetError):
            # 客户端断开连接，正常退出
            pass

    def _send_404(self):
        self.send_response(404)
        self.send_header('Content-Type', 'text/plain')
        self.end_headers()
        self.wfile.write(b'Not Found')


# ============================================================
# 多线程HTTP服务器
# ============================================================
class ThreadedHTTPServer(ThreadingMixIn, HTTPServer):
    """多线程HTTP服务器 - 每个请求独立线程处理，避免/video阻塞其他请求"""
    daemon_threads = True
    allow_reuse_address = True


# ============================================================
# 启动Web服务器
# ============================================================
def run_web_server(port=8080):
    """启动HTTP Web服务器"""
    try:
        server = ThreadedHTTPServer(('0.0.0.0', port), RequestHandler)
        logger.info("Web服务器启动成功: http://0.0.0.0:%d", port)
        server.serve_forever()
    except Exception as e:
        logger.error("Web服务器启动失败: %s", e)
