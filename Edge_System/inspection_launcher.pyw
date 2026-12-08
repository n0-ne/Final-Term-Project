"""Run the PC Edge worker for the inspection selected in the desktop window."""

import hashlib
import os
from pathlib import Path
from queue import Empty, SimpleQueue
import subprocess
import sys
import tempfile
from threading import Thread
import tkinter as tk
from tkinter import messagebox, ttk
from urllib.parse import urlsplit
import webbrowser


ROOT = Path(__file__).resolve().parent
RUNTIME = ROOT / '.edge-runtime'
SERVER = os.environ.get('EDGE_SERVER_URL', 'https://dbrwogud46.pythonanywhere.com').rstrip('/')
WEIGHTS_NAME = 'yolov5s.pt'
WEIGHTS_URL = f'https://github.com/ultralytics/yolov5/releases/download/v7.0/{WEIGHTS_NAME}'
WEIGHTS_SHA = '8b3b748c1e592ddd8868022e8732fde20025197328490623cc16c6f24d0782ee'
WEIGHTS_SIZE = 14808437
HIDE_WINDOW = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
PYTHON = Path(sys.executable)
if PYTHON.name.lower() == 'pythonw.exe':
    PYTHON = PYTHON.with_name('python.exe')


def child_environment():
    env = os.environ.copy()
    env.pop('EDGE_TOKEN', None)
    env.update(
        PYTHONIOENCODING='utf-8',
        YOLOv5_AUTOINSTALL='false',
        YOLOV5_CONFIG_DIR=str(RUNTIME),
        YOLO_CONFIG_DIR=str(RUNTIME),
        MPLCONFIGDIR=str(RUNTIME),
    )
    return env


def run_logged(args, log, env):
    with subprocess.Popen(
        args, cwd=ROOT, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        encoding='utf-8', errors='replace', creationflags=HIDE_WINDOW,
    ) as process:
        for line in process.stdout:
            log(line.rstrip())
        return process.wait()


def prepare_packages(log, env):
    probe = (
        'import sys; sys.path.insert(0, "YOLOv5"); '
        'import cv2, requests; from models.common import DetectMultiBackend; '
        'from torchvision.ops import batched_nms'
    )
    if subprocess.run(
        [PYTHON, '-c', probe], cwd=ROOT, env=env, stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL, creationflags=HIDE_WINDOW,
    ).returncode == 0:
        return

    log('첫 실행에 필요한 YOLO CPU 패키지를 설치합니다. 다운로드에 몇 분이 걸릴 수 있습니다.')
    pip = [PYTHON, '-m', 'pip', '--isolated', '--disable-pip-version-check',
           'install', '--no-cache-dir', '--progress-bar', 'off']
    commands = [
        [*pip, '--index-url', 'https://download.pytorch.org/whl/cpu', 'torch==2.9.1', 'torchvision==0.24.1'],
        [*pip, '--index-url', 'https://pypi.org/simple', '-r', str(ROOT / 'YOLOv5' / 'requirements.txt')],
        [PYTHON, '-c', probe],
    ]
    for command in commands:
        if run_logged(command, log, env) != 0:
            raise RuntimeError('YOLO 실행 환경을 준비하지 못했습니다. 위 설치 로그를 확인하세요.')


def valid_weights(path):
    if not path.is_file() or path.stat().st_size != WEIGHTS_SIZE:
        return False
    with path.open('rb') as source:
        return hashlib.file_digest(source, 'sha256').hexdigest() == WEIGHTS_SHA


def prepare_weights(log, requests):
    cached = RUNTIME / WEIGHTS_NAME
    for path in (ROOT / 'YOLOv5' / WEIGHTS_NAME, cached):
        if valid_weights(path):
            return path

    log('Ultralytics 공식 YOLOv5s 모델을 다운로드합니다.')
    temporary = None
    try:
        with requests.get(WEIGHTS_URL, stream=True, timeout=(10, 60)) as response:
            response.raise_for_status()
            with tempfile.NamedTemporaryFile(dir=RUNTIME, prefix='weights-', suffix='.tmp', delete=False) as output:
                temporary = Path(output.name)
                downloaded = 0
                for chunk in response.iter_content(256 * 1024):
                    downloaded += len(chunk)
                    if downloaded > WEIGHTS_SIZE:
                        raise RuntimeError('다운로드한 모델의 크기가 올바르지 않습니다.')
                    output.write(chunk)
        if not valid_weights(temporary):
            raise RuntimeError('다운로드한 모델의 SHA-256이 공식 모델과 일치하지 않습니다.')
        temporary.replace(cached)
        return cached
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def analyze_inspection(inspection_id, username, password, log):
    origin = urlsplit(SERVER)
    loopback = origin.scheme == 'http' and origin.hostname in {'127.0.0.1', 'localhost', '::1'}
    if (not origin.hostname or (origin.scheme != 'https' and not loopback)
            or origin.username or origin.password or origin.path or origin.query or origin.fragment):
        raise RuntimeError('서버 주소를 확인하세요.')

    RUNTIME.mkdir(exist_ok=True)
    env = child_environment()
    prepare_packages(log, env)
    import requests

    with requests.Session() as session:
        log('직원 계정을 확인합니다.')
        auth = session.post(
            f'{SERVER}/api-token-auth/', json={'username': username, 'password': password},
            timeout=(10, 25), allow_redirects=False,
        )
        if auth.status_code in (400, 401, 403):
            raise RuntimeError('직원 계정의 아이디와 비밀번호를 확인하세요.')
        if auth.status_code != 200:
            raise RuntimeError(f'서버 로그인 실패 (HTTP {auth.status_code})')
        token = auth.json()['token']
        session.headers['Authorization'] = f'Token {token}'
        detail = f'{SERVER}/api_root/return-inspections/{inspection_id}/'
        response = session.get(detail, timeout=(10, 25), allow_redirects=False)
        if response.status_code == 404:
            raise RuntimeError(f'검수 ID {inspection_id}를 조회할 수 없습니다.')
        if response.status_code != 200:
            raise RuntimeError(f'검수 조회 실패 (HTTP {response.status_code})')
        status = response.json()['status']
        if status == 'analyzed':
            return f'검수 ID {inspection_id}는 분석 완료 상태입니다. 웹에서 결과를 확인하세요.'
        if status != 'pending':
            raise RuntimeError(f'검수 ID {inspection_id}는 분석 중입니다. 잠시 뒤 결과를 확인하세요.')

        weights = prepare_weights(log, requests)
        log(f'검수 ID {inspection_id}의 원본 사진을 YOLO로 분석합니다.')
        command = [PYTHON, '-u', str(ROOT / 'return_worker.py'), '--server', SERVER,
                   '--device', 'cpu', '--weights', str(weights), '--inspection-id', str(inspection_id)]
        exit_code = run_logged(command, log, {**env, 'EDGE_TOKEN': token})
        if exit_code != 0:
            # The server may finish saving after a response timeout.
            response = session.get(detail, timeout=(10, 25), allow_redirects=False)
            if response.status_code != 200 or response.json().get('status') != 'analyzed':
                raise RuntimeError('검출을 완료하지 못했습니다. 서버 응답과 위 로그를 확인하세요.')
        return f'검수 ID {inspection_id} 분석 완료'


class Launcher(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title('공용장비 검출')
        self.minsize(600, 435)
        self.events = SimpleQueue()
        self.running = False
        self.protocol('WM_DELETE_WINDOW', self.close)

        panel = ttk.Frame(self, padding=18)
        panel.grid(sticky='nsew')
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)
        panel.columnconfigure(1, weight=1)
        panel.rowconfigure(7, weight=1)
        ttk.Label(panel, text='대여·반납 사진 검출', font=('맑은 고딕', 16, 'bold')).grid(
            row=0, column=0, columnspan=2, sticky='w', pady=(0, 8),
        )
        ttk.Label(panel, text=SERVER).grid(row=1, column=0, columnspan=2, sticky='w', pady=(0, 8))
        self.entries = []
        for row, label in enumerate(('검수 ID', '직원 아이디', '비밀번호'), 2):
            ttk.Label(panel, text=label).grid(row=row, column=0, sticky='w', pady=3, padx=(0, 12))
            entry = ttk.Entry(panel, show='•' if label == '비밀번호' else '')
            entry.grid(row=row, column=1, sticky='ew', pady=3)
            self.entries.append(entry)
        self.entries[0].focus_set()

        actions = ttk.Frame(panel)
        actions.grid(row=5, column=0, columnspan=2, sticky='w', pady=10)
        self.detect = ttk.Button(actions, text='검출 시작', command=self.start_detection)
        self.detect.pack(side='left', padx=(0, 8))
        ttk.Button(actions, text='웹에서 결과 열기', command=self.open_result).pack(side='left')
        self.status = tk.StringVar(value='대기 중인 검수 ID와 직원 계정을 입력하세요.')
        ttk.Label(panel, textvariable=self.status, wraplength=550).grid(
            row=6, column=0, columnspan=2, sticky='w', pady=(0, 8),
        )
        self.logs = tk.Text(panel, height=10, wrap='word', state='disabled', relief='solid', borderwidth=1)
        self.logs.grid(row=7, column=0, columnspan=2, sticky='nsew')
        self.after(100, self.read_events)

    def inspection_id(self):
        value = self.entries[0].get().strip()
        if not value.isascii() or not value.isdecimal() or len(value) > 19 or not 0 < int(value) <= 2**63 - 1:
            messagebox.showerror('검수 ID 확인', '검수 ID를 양의 정수로 입력하세요.', parent=self)
            self.entries[0].focus_set()
            return None
        return int(value)

    def start_detection(self):
        if self.running:
            return
        inspection_id = self.inspection_id()
        if inspection_id is None:
            return
        username = self.entries[1].get().strip()
        password = self.entries[2].get()
        if not username or not password:
            messagebox.showerror('계정 확인', '직원 아이디와 비밀번호를 입력하세요.', parent=self)
            return
        self.entries[2].delete(0, 'end')
        for entry in self.entries:
            entry.state(['disabled'])
        self.running = True
        self.detect.state(['disabled'])
        self.status.set(f'검수 ID {inspection_id} 처리 중')
        self.logs.configure(state='normal')
        self.logs.delete('1.0', 'end')
        self.logs.configure(state='disabled')
        Thread(target=self.perform_detection, args=(inspection_id, username, password), daemon=True).start()

    def perform_detection(self, inspection_id, username, password):
        def log(line):
            self.events.put(('log', line))

        try:
            message = analyze_inspection(inspection_id, username, password, log)
        except RuntimeError as error:
            message = str(error)
        except (OSError, ValueError, KeyError):
            message = '서버 연결이나 실행 파일을 확인한 뒤 다시 시도하세요.'
        self.events.put(('finished', message))

    def read_events(self):
        try:
            while True:
                kind, message = self.events.get_nowait()
                if kind == 'log':
                    self.logs.configure(state='normal')
                    self.logs.insert('end', message + '\n')
                    self.logs.see('end')
                    self.logs.configure(state='disabled')
                else:
                    self.running = False
                    self.detect.state(['!disabled'])
                    for entry in self.entries:
                        entry.state(['!disabled'])
                    self.status.set(message)
        except Empty:
            self.after(100, self.read_events)

    def open_result(self):
        inspection_id = self.inspection_id()
        if inspection_id is not None:
            webbrowser.open(f'{SERVER}/inspection-results/{inspection_id}/')

    def close(self):
        if self.running:
            messagebox.showinfo('검출 진행 중', '현재 검수가 끝난 뒤 창을 닫아 주세요.', parent=self)
        else:
            self.destroy()


if __name__ == '__main__':
    Launcher().mainloop()
