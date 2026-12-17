"""Local CP33 control panel. Monitor credentials stay inside read-only clients."""
import argparse
import concurrent.futures
import json
import math
import os
import re
from pathlib import Path
import shutil
import socket
import subprocess
import threading
import time

ROOT = Path(__file__).resolve().parent.parent
for key, relative in {'TEMP': 'tmp', 'TMP': 'tmp', 'TMPDIR': 'tmp',
                      'PYTHONPYCACHEPREFIX': 'cache/pycache'}.items():
    os.environ[key] = str(ROOT / relative)
    (ROOT / relative).mkdir(parents=True, exist_ok=True)
from flask import Flask, jsonify, request, send_file, Response
import requests

app = Flask(__name__)
app.config['MAX_CONTENT_LENGTH'] = 4096
PORT = int(os.environ.get('DASHBOARD_PORT', '8888'))
if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='Local three-platform dashboard')
    parser.add_argument('--port', type=int, default=PORT)
    PORT = parser.parse_args().port
if not 1 <= PORT <= 65535:
    raise ValueError('Port must be between 1 and 65535')
LOCAL_HOSTS = (f'127.0.0.1:{PORT}', f'localhost:{PORT}')
TARGET = 1797505200
BASE = ROOT / 'dashboard'
STATE = BASE / 'checklist_state.json'
KEYS = ('login', 'buyers', 'etiquette', 'test_events', 'stop_drill')
CHANNELS = {
    'bili': {'port': 7860, 'script': 'start_bili.ps1', 'venv': 'bili',
             'cp33_params': {'project_id': '1008877', 'screen_id': '1045643', 'sku_id': '2001190', 'price': '108元', 'time_start': '2026-12-17T19:00:00'}},
    'cpp': {'port': 5000, 'script': 'start_cpp.ps1', 'venv': 'cpp',
            'cp33_params': {'eventMainId': '7454', '时间偏移（毫秒）': '0', 'TUI 北京时间': '2026-12-17 19:00:00', 'ticketTypeId': '登录后查询 D2 普通票'}},
    'qigumi': {'port': 8765, 'script': 'start_qigumi.ps1', 'venv': 'qigumi',
               'cp33_params': {'北京时间': '2026-12-17 19:00:00', 'target_ts': '1797505200', 'goods_id / SKU': '登录后在官方商品核对'}},
}
NOTES = dict.fromkeys(('bili', 'cpp', 'qigumi', 'master'), 'README.md')
state_lock = threading.Lock()
action_lock = threading.RLock()
snapshot_lock = threading.Lock()
process_cache = (0, [])
pending = {}
stock_lock = threading.Lock()
stock_cache = None
stock_cached_at = float('-inf')


def ps(script, timeout=8):
    result = subprocess.run(['powershell.exe', '-NoProfile', '-NonInteractive', '-Command', script],
                            capture_output=True, encoding='utf-8-sig', errors='replace', timeout=timeout,
                            creationflags=subprocess.CREATE_NO_WINDOW)
    if result.returncode:
        raise RuntimeError('Windows process inspection/control failed')
    return result.stdout.strip()


def processes(fresh=False):
    global process_cache
    with snapshot_lock:
        if not fresh and time.monotonic() - process_cache[0] < 2:
            return process_cache[1]
        raw = ps("[Console]::OutputEncoding=[Text.UTF8Encoding]::new(); @(Get-CimInstance Win32_Process | Select-Object ProcessId,ParentProcessId,ExecutablePath,CommandLine,CreationDate) | ConvertTo-Json -Compress")
        rows = json.loads(raw or '[]')
        if isinstance(rows, dict):
            rows = [rows]
        process_cache = (time.monotonic(), rows)
        return rows


def is_launcher(row, script):
    exe = Path(row.get('ExecutablePath') or '').name.lower()
    if exe not in ('powershell.exe', 'pwsh.exe'):
        return False
    tokens = [s.strip('"').lower() for s in re.findall(r'"[^"]*"|\S+', row.get('CommandLine') or '')]
    return any(token == '-file' and i + 1 < len(tokens) and tokens[i + 1] == str(ROOT / script).lower()
               for i, token in enumerate(tokens))


def owned(row, rows=()):
    prefix = str(ROOT).lower() + '\\'
    exe = (row.get('ExecutablePath') or '').lower()
    direct = exe.startswith(prefix) or any(is_launcher(row, c['script']) for c in CHANNELS.values())
    if direct:
        return True
    # Windows venv python.exe forwards to its base interpreter outside the venv.
    # Accept only Python descendants with an unbroken, inspected project ancestry.
    if Path(exe).name not in ('python.exe', 'pythonw.exe'):
        return False
    by_id = {int(r['ProcessId']): r for r in rows}
    parent = int(row['ParentProcessId'])
    seen = {int(row['ProcessId'])}
    while parent in by_id and parent not in seen:
        seen.add(parent)
        ancestor = by_id[parent]
        if owned(ancestor):
            return True
        if Path((ancestor.get('ExecutablePath') or '').lower()).name not in ('python.exe', 'pythonw.exe'):
            return False
        parent = int(ancestor['ParentProcessId'])
    return False


def channel_processes(name, rows):
    c = CHANNELS[name]
    selected = set()
    for row in rows:
        cmd = (row.get('CommandLine') or '').lower()
        exe = (row.get('ExecutablePath') or '').lower()
        launcher = is_launcher(row, c['script'])
        venv = str(ROOT / '.venvs' / c['venv']).lower() + '\\'
        entry = {'bili': 'main.py', 'cpp': 'webui_server.py', 'qigumi': 'qigumi_grabber'}[name]
        if owned(row, rows) and (launcher or (exe.startswith(venv) and (entry in cmd or name == 'qigumi'))):
            selected.add(int(row['ProcessId']))
    while True:
        children = {int(r['ProcessId']) for r in rows if int(r['ParentProcessId']) in selected and owned(r, rows)}
        added = children - selected
        if not added:
            break
        selected.update(added)
    return selected


def port_open(port):
    try:
        with socket.create_connection(('127.0.0.1', port), timeout=.6):
            return True
    except OSError:
        return False


def count_files(path, pattern):
    return sum(1 for p in path.glob(pattern) if p.is_file())


def checklist():
    if not STATE.exists():
        return dict.fromkeys(KEYS, False)
    try:
        saved = json.loads(STATE.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return dict.fromkeys(KEYS, False)
    return {k: saved.get(k) is True for k in KEYS} if isinstance(saved, dict) else dict.fromkeys(KEYS, False)


def status(name, rows, inspection_error=False):
    c = CHANNELS[name]
    listening = port_open(c['port'])
    alive = bool(channel_processes(name, rows))
    extra = {'webui_running': listening, 'process_detected': alive,
             'starting': time.monotonic() - pending.get(name, -100) < 30}
    if inspection_error:
        extra['process_check_error'] = '进程检查不可用；仅有端口状态，停止操作将重新核验'
    if name == 'bili':
        p = ROOT / 'repos/biliTickerBuy/cookies.json'
        detected = p.is_file() and p.stat().st_size > 0
        detail = '已检测到非空 cookies.json' if detected else '未检测到非空 cookies.json'
    elif name == 'cpp':
        n = count_files(ROOT / 'repos/RanaRun', 'environment_*.json')
        detected, detail = n > 0, f'{n} 个环境文件'
        if listening:
            try:
                session = requests.Session()
                session.trust_env = False
                response = session.get('http://127.0.0.1:5000/api/status', timeout=.6)
                data = response.json()
                if response.ok and type(data.get('process_count')) is int:
                    extra['process_count'] = data['process_count']
            except (requests.RequestException, ValueError):
                extra['status_detail'] = 'CPP 状态接口暂不可用'
    else:
        n = count_files(ROOT / 'repos/accounts', '*.json')
        detected, detail = n > 0, f'{n} 个账号文件'
        extra['task_config_count'] = count_files(ROOT / 'repos/Gugugaga/task_configs', '*.json')
        extra['webui_config_detected'] = (ROOT / 'repos/config.json').is_file()
    return dict(name=name, id=name, running=listening or alive, port=c['port'],
                url=f"http://127.0.0.1:{c['port']}", login_detected=detected,
                login_detail=detail, cp33_params=c['cp33_params'], extra=extra)


@app.before_request
def local_only():
    if request.host not in LOCAL_HOSTS:
        return jsonify(error='Invalid local host'), 403
    if request.method == 'POST':
        origin = request.headers.get('Origin')
        if origin and origin not in tuple('http://' + host for host in LOCAL_HOSTS):
            return jsonify(error='Foreign origin denied'), 403
        if not request.is_json:
            return jsonify(error='JSON required'), 415


@app.after_request
def headers(response):
    response.headers['Cache-Control'] = 'no-store'
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['X-Frame-Options'] = 'DENY'
    return response


@app.get('/')
def index():
    return send_file(BASE / 'index.html')


@app.get('/api/overview')
def overview():
    try:
        rows, failed = processes(), False
    except (RuntimeError, subprocess.SubprocessError, ValueError):
        rows, failed = [], True
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
        channels = list(pool.map(lambda n: status(n, rows, failed), CHANNELS))
    disks = {}
    for label, path in (('repository', ROOT), ('system', Path(os.environ.get('SystemDrive', ROOT.anchor)) / '/')):
        try:
            disks[label] = {'drive': path.anchor, 'free_gb': round(shutil.disk_usage(path).free / 1024**3, 2)}
        except OSError:
            disks[label] = {'drive': path.anchor, 'free_gb': None}
    events_path = BASE / 'test_events_verified.json'
    events = json.loads(events_path.read_text(encoding='utf-8')) if events_path.exists() else [
        {'platform': platform, 'id': str(i), 'verification': '任务指定候选；下单前重新确认在售与库存'}
        for platform, ids in [('bili', [1008758, 1008623, 1008937, 1008064]), ('cpp', [7733, 7697, 7676, 7536])] for i in ids]
    with state_lock:
        saved = checklist()
    return jsonify(suite_root=str(ROOT), server_pid=os.getpid(), server_epoch=time.time(), target_epoch=TARGET, disks=disks,
                   channels=channels, test_events=events, checklist=saved)


# These clients never submit orders, refresh login, or write credential files.
def read_json(url, *, headers=None, cookies=None, params=None):
    with requests.Session() as session:
        session.trust_env = False
        if headers:
            session.headers.update(headers)
        if cookies:
            session.cookies.update(cookies)
        response = session.get(url, params=params, timeout=4, allow_redirects=False)
        response.raise_for_status()
        if response.is_redirect:
            raise ValueError('Redirect refused')
        return response.json()


def number(value):
    if isinstance(value, bool) or value is None:
        return None
    try:
        result = float(value)
        return result if math.isfinite(result) else None
    except (TypeError, ValueError):
        return None


def positive(value):
    value = number(value)
    return value is not None and value > 0


def bili_stock():
    data = read_json('https://show.bilibili.com/api/ticket/project/getV2',
                     params={'version': '134', 'id': '1008877', 'project_id': '1008877'},
                     headers={'User-Agent': 'Mozilla/5.0', 'Referer': 'https://show.bilibili.com/'})
    screen = next(s for s in data['data']['screen_list'] if str(s['id']) == '1045643')
    sku = next(s for s in screen['ticket_list'] if str(s['id']) == '2001190')
    price = number(sku.get('price'))
    return dict(sku_id='2001190', name=public_text(sku.get('desc')),
                price=price / 100 if price is not None else None,
                clickable=sku.get('clickable') in (True, 1, '1'),
                sale_flag=public_text(sku.get('sale_flag')),
                sale_flag_number=number(sku.get('sale_flag_number')),
                num=number(sku.get('num')), sale_start=number(sku.get('sale_start')),
                available=sku.get('clickable') in (True, 1, '1'))


def cpp_stock():
    environments = sorted((ROOT / 'repos/RanaRun').glob('environment_*.json'), key=lambda p: p.stat().st_mtime, reverse=True)
    if not environments:
        raise ValueError('Login environment unavailable')
    env = json.loads(environments[0].read_text(encoding='utf-8-sig'))
    headers = {k: v for k, v in env.get('header', {}).items() if k.lower() not in ('cookie', 'host')}
    if 'userAgent' in headers:
        headers['User-Agent'] = headers.pop('userAgent')
    cookies = env.get('cookie', {})
    if isinstance(cookies, str):
        cookies = dict(part.strip().split('=', 1) for part in cookies.split(';') if '=' in part)
    data = read_json('https://www.allcpp.cn/allcpp/ticket/getTicketTypeList.do',
                     params={'eventMainId': '7454'}, headers=headers, cookies=cookies)
    items = data if isinstance(data, list) else data['ticketTypeList']
    sku = next(s for s in items if str(s['id']) == '6526')
    price = number(sku.get('ticketPrice'))
    return dict(id='6526', name=public_text(sku.get('ticketName')),
                price=price / 100 if price is not None else None,
                remainderNum=number(sku.get('remainderNum')),
                sellStartTime=number(sku.get('sellStartTime')),
                available=positive(sku.get('remainderNum')))


QIGUMI_READ = r'''
import contextlib, json, os, sys
# Discard library diagnostics, including exceptions containing credential values.
out = sys.stdout
with open(os.devnull, 'w') as sink, contextlib.redirect_stdout(sink), contextlib.redirect_stderr(sink):
    try:
        from qigumi_grabber.account import AccountManager
        from qigumi_grabber.client import _do_request, parse_resp
        from qigumi_grabber.goods import SELL_BUTTON_STATUS
        # A monitor must never migrate or save account environments.
        from qigumi_grabber.account import Account
        Account.save = lambda self: None
        client = AccountManager().list_accounts()[0].get_client()
        client._do = lambda method, url, headers, **kw: _do_request(
            method, url, headers, timeout=4, retry=0, proxies=client.proxies, **kw)
        result = parse_resp(client.get_goods_detail('300083295'))
        if not result['ok']:
            raise ValueError()
        body = result['body']
        venue = next(v for v in body['ticket_goods_data']['venue_list'] if str(v['id']) == '10563')
        sku = next(s for s in venue['ticket_sku_list'] if str(s['sku_id']) == '32619')
        data = {k: sku.get(k) for k in ('name', 'price', 'ticket_surplus_store', 'store')}
        data['sell_start_time'] = venue.get('sell_start_time', body.get('sell_start_time'))
        data['button_status_name'] = SELL_BUTTON_STATUS.get(venue.get('button_status'), '未知')
    except Exception:
        data = None
out.write(json.dumps(data, ensure_ascii=True))
'''


def qigumi_stock():
    env = os.environ.copy()
    env.update(PYTHONPATH=str(ROOT / 'repos'), QIGUMI_GRABBER_CONFIG=str(ROOT / 'repos/config.json'))
    result = subprocess.run([str(ROOT / '.venvs/qigumi/Scripts/python.exe'), '-c', QIGUMI_READ],
                            cwd=ROOT, env=env, capture_output=True, timeout=8,
                            encoding='utf-8', creationflags=subprocess.CREATE_NO_WINDOW)
    data = json.loads(result.stdout)
    if result.returncode or not isinstance(data, dict):
        raise ValueError('Goods read unavailable')
    return dict(sku_id='32619', name=public_text(data.get('name')), price=number(data.get('price')),
                ticket_surplus_store=number(data.get('ticket_surplus_store')), store=number(data.get('store')),
                button_status_name=public_text(data.get('button_status_name')),
                sell_start_time=number(data.get('sell_start_time')),
                available=positive(data.get('ticket_surplus_store')))


SENSITIVE = re.compile(r'cookie|authorization|bearer|token|reg[_-]?id|phone|mobile|password|身份证|手机号|证件|real.?name', re.I)


def public_text(value):
    # Public labels only. Never stringify containers from an upstream response.
    if not isinstance(value, (str, int, float)):
        return None
    value = str(value)
    if SENSITIVE.search(value) or re.search(r'[A-Za-z0-9_=-]{24,}|\d{11,}|https?://', value):
        return '[已隐藏敏感内容]'
    return re.sub(r'[\x00-\x1f\x7f-\x9f]', '', value)[:160]


def stock_item(name):
    try:
        item = {'bili': bili_stock, 'cpp': cpp_stock, 'qigumi': qigumi_stock}[name]()
        item['ok'] = True
    except Exception:
        # Exception strings and upstream bodies can contain cookies or personal data.
        item = {'ok': False, 'available': False, 'error': '平台余量读取暂不可用'}
    item['checked_at'] = time.time()
    return name, item


@app.get('/api/stock')
def stock():
    global stock_cache, stock_cached_at
    force = request.args.get('force') == '1'
    # Serialize fills, including failed reads; concurrent tabs share one snapshot.
    with stock_lock:
        cached = stock_cache is not None and time.monotonic() - stock_cached_at < (5 if force else 10)
        if not cached:
            with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
                platforms = dict(pool.map(stock_item, CHANNELS))
            stock_cache = dict(checked_at=time.time(), platforms=platforms)
            stock_cached_at = time.monotonic()
        payload = dict(stock_cache, cached=cached, server_epoch=time.time())
    return jsonify(payload)


def sanitized_lines(lines):
    """Reconstruct countdown/status messages; never forward arbitrary log bodies."""
    output = []
    for raw in lines[-8:]:
        if not isinstance(raw, str):
            continue
        raw = re.sub(r'\x1b\[[0-?]*[ -/]*[@-~]', '', raw)[:4096]
        stamp = re.search(r'\b20\d{2}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}\b', raw)
        prefix = '[' + stamp[0] + '] ' if stamp else ''
        # Match only numeric durations, so an adjacent unknown value cannot escape.
        duration = re.search(
            r'(倒计时|剩余|等待|countdown|距离开票|距开抢|距离开始抢票还有|还有)\s*[:：=]?\s*'
            r'(\d{1,3}:\d{2}:\d{2}(?:\.\d{1,3})?|(?:\d{1,8}(?:\.\d{1,3})?\s*(?:天|小时|分钟|分|秒|s)\s*)+)(?![\w.])', raw, re.I)
        state = re.search(r'\bstatus=(waiting|running|success|failed|stopped|error)\b', raw)
        sensitive = SENSITIVE.search(raw) or re.search(r'\d{11,}', raw)
        if duration and not sensitive:
            message = '倒计时 · ' + duration[1] + ' ' + duration[2]
        elif state:
            message = 'status=' + state[1]
        elif re.search(r'支付|付款|锁单|SUCCESS', raw, re.I):
            message = '检测到订单或支付消息，请在官方窗口核对'
        else:
            message = '工作进程日志已更新（详细内容已隐藏）'
        # Payment links are permitted only on known payment hosts, with no identity
        # or authentication fields. All other URLs stay in the original window.
        for candidate in re.findall(r'https://qr\.alipay\.com/[A-Za-z0-9]+(?=[\s"\']|$)', raw):
            # Only the public QR-code path; arbitrary URL parameters can carry secrets.
            if not sensitive and len(candidate) <= 256:
                message += ' · 支付链接：' + candidate
        output.append(prefix + message)
    return output


def log_tail(path):
    with path.open('rb') as handle:
        size = handle.seek(0, 2)
        handle.seek(max(0, size - 32768))
        data = handle.read(32768)
        if size > 32768:
            data = data.partition(b'\n')[2]
        stamp = os.fstat(handle.fileno()).st_mtime
    return sanitized_lines(data.decode('utf-8', errors='replace').splitlines()), stamp


def file_worker(name, rows, inspection_failed):
    log_dirs = ([ROOT / 'logs/bili', ROOT / 'repos/biliTickerBuy/btb_logs'] if name == 'bili'
                else [ROOT / 'logs/qigumi', ROOT / 'repos/Gugugaga/logs'])
    candidates = [p for directory in log_dirs for p in directory.glob('*.log') if p.is_file()]
    path = max(candidates, key=lambda p: p.stat().st_mtime) if candidates else None
    active = False
    entry = ROOT / ('repos/biliTickerBuy/main.py' if name == 'bili' else 'repos/Gugugaga/grab_window.py')
    for row in rows:
        if Path(row.get('ExecutablePath') or '').name.lower() not in ('python.exe', 'pythonw.exe'):
            continue
        tokens = [s.strip('"').lower() for s in re.findall(r'"[^"]*"|\S+', row.get('CommandLine') or '')]
        for i, token in enumerate(tokens):
            absolute_entry = token == str(entry).lower()
            relative_bili = (name == 'bili' and token == 'main.py' and owned(row, rows)
                             and int(row['ProcessId']) in channel_processes('bili', rows))
            if (absolute_entry or relative_bili) and owned(row, rows) and (name != 'bili' or tokens[i + 1:i + 2] == ['buy']):
                active = True
        if name == 'qigumi' and owned(row, rows) and 'qigumi_grabber' in tokens:
            # Tasks run in threads inside this package process; the dashboard cannot
            # infer whether an order task exists from process inspection alone.
            active = True
    result = dict(running=active, status=('平台进程运行中（任务请在平台核对）' if name == 'qigumi' else '进程运行中') if active else '未检测到工作进程', lines=[], updated_at=time.time())
    if inspection_failed:
        result.update(status='状态未知', error='进程检查暂不可用')
    try:
        if path is None:
            raise FileNotFoundError()
        result['lines'], result['last_log_at'] = log_tail(path)
    except OSError:
        result['error'] = '日志暂不可用'
    return result


def cpp_worker():
    data = read_json('http://127.0.0.1:5000/api/process/list')
    if data.get('success') is not True:
        raise ValueError('Worker listing unavailable')
    active = [p for p in data['data'] if p.get('status') == 'running' and p.get('mode') in ('presale', 'resale')]
    lines = []
    for proc in active:
        identifier = proc.get('id')
        if not isinstance(identifier, str) or not re.fullmatch(r'[a-zA-Z0-9-]{1,64}', identifier):
            continue
        log = read_json('http://127.0.0.1:5000/api/process/logs', params={'process_id': identifier, 'lines': 8})
        if log.get('success') is not True:
            raise ValueError('Worker logs unavailable')
        lines.extend(sanitized_lines(log['data']['logs']))
    return dict(running=bool(active), status='运行中' if active else '未检测到工作进程',
                lines=lines[-8:], updated_at=time.time())


@app.get('/api/workers')
def workers():
    try:
        # Share the inspected snapshot so launcher ancestry remains available.
        rows = processes()
        failed = False
    except Exception:
        rows, failed = [], True
    result = {name: file_worker(name, rows, failed) for name in ('bili', 'qigumi')}
    try:
        result['cpp'] = cpp_worker()
    except Exception:
        result['cpp'] = dict(running=False, status='状态未知', lines=[], error='CPP 工作进程读取暂不可用', updated_at=time.time())
    return jsonify(server_epoch=time.time(), workers=result)


@app.post('/api/checklist')
def update_checklist():
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or data.get('id') not in KEYS or type(data.get('checked')) is not bool:
        return jsonify(error='Expected a known id and boolean checked'), 400
    with state_lock:
        saved = checklist()
        saved[data['id']] = data['checked']
        temp = STATE.with_suffix('.json.tmp')
        with temp.open('w', encoding='utf-8') as f:
            json.dump(saved, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temp, STATE)
    return jsonify(checklist=saved)


def start(name):
    c = CHANNELS[name]
    rows = processes(fresh=True)
    if port_open(c['port']) or channel_processes(name, rows):
        return {'ok': True, 'message': '通道已启动'}
    if time.monotonic() - pending.get(name, -100) < 30:
        return {'ok': True, 'message': '启动中，请稍候'}
    subprocess.Popen(['powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', str(ROOT / c['script'])],
                     cwd=ROOT, env=os.environ.copy(), creationflags=subprocess.CREATE_NEW_CONSOLE)
    pending[name] = time.monotonic()
    return {'ok': True, 'message': '已打开独立启动窗口；启动界面不会自动创建购票任务'}


def stop(name):
    rows = processes(fresh=True)
    selected = channel_processes(name, rows)
    # Inspect listener PIDs, then only admit processes verifiably in this project.
    raw = ps(f"@(Get-NetTCPConnection -State Listen -LocalPort {CHANNELS[name]['port']} -ErrorAction SilentlyContinue | Select-Object -ExpandProperty OwningProcess -Unique) | ConvertTo-Json -Compress")
    listeners = json.loads(raw or '[]')
    if isinstance(listeners, int):
        listeners = [listeners]
    refused = False
    by_id = {int(r['ProcessId']): r for r in rows}
    for pid in listeners:
        if pid in by_id and owned(by_id[pid], rows):
            selected.add(pid)
        else:
            refused = True
    # Include workers attached to a listener even when launched outside our launcher.
    while True:
        more = {int(r['ProcessId']) for r in rows if int(r['ParentProcessId']) in selected and owned(r, rows)} - selected
        if not more:
            break
        selected.update(more)
    selected.discard(os.getpid())
    # Revalidate creation time and ownership just before killing to prevent PID reuse.
    fresh = {int(r['ProcessId']): r for r in processes(fresh=True)}
    valid = [pid for pid in selected if pid in fresh and owned(fresh[pid], list(fresh.values())) and fresh[pid]['CreationDate'] == by_id[pid]['CreationDate']]
    if valid:
        ps('$ErrorActionPreference="Stop"; ' + '\n'.join(
            f'if (Get-Process -Id {pid} -ErrorAction SilentlyContinue) {{ Stop-Process -Id {pid} -Force -ErrorAction Stop }}' for pid in valid))
    pending.pop(name, None)
    remaining = channel_processes(name, processes(fresh=True))
    listening = port_open(CHANNELS[name]['port'])
    ok = not refused and not remaining and not listening
    return {'ok': ok, 'stopped_count': len(valid), 'message': '通道已停止，请在官方平台核对并取消多余未付款订单' if ok else '未完全停止：端口仍占用、进程仍运行或进程归属无法确认，请检查通道窗口'}


@app.post('/api/channel/<name>/<action>')
def channel_action(name, action):
    if name not in CHANNELS or action not in ('start', 'stop'):
        return jsonify(error='Unknown channel or action'), 404
    with action_lock:
        try:
            result = (start if action == 'start' else stop)(name)
            return jsonify(result), 200 if result['ok'] else 409
        except (OSError, RuntimeError, subprocess.SubprocessError, ValueError):
            return jsonify(error='本机进程操作失败，请检查启动窗口；没有确认停止成功'), 503


@app.post('/api/channels/<action>')
def batch_action(action):
    if action not in ('start_all', 'stop_all'):
        return jsonify(error='Unknown action'), 404
    results = {}
    with action_lock:
        for name in CHANNELS:
            try:
                results[name] = (start if action == 'start_all' else stop)(name)
            except (OSError, RuntimeError, subprocess.SubprocessError, ValueError):
                results[name] = {'ok': False, 'message': '操作失败，请检查通道窗口'}
    return jsonify(ok=all(r['ok'] for r in results.values()), results=results)


@app.get('/api/notes/<name>')
def notes(name):
    if name not in NOTES:
        return jsonify(error='Unknown notes'), 404
    return Response((ROOT / NOTES[name]).read_text(encoding='utf-8-sig'), content_type='text/plain; charset=utf-8')


if __name__ == '__main__':
    app.run(host='127.0.0.1', port=PORT, debug=False, threaded=True, use_reloader=False)
