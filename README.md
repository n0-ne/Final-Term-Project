# 공용장비 대여·반납 검수

- `Edge_System/web_inference.py` — 웹 검출 버튼에서 실행하는 YOLOv5s·VR QR 분석
- `Edge_System/return_worker.py` — 개발·오프라인 검증용 PC 워커
- `Edge_System/YOLOv5/` — 재사용한 YOLOv5 검출기
- `Service_System/` — Django 서버와 반납 검수 API
- `Client_System/` — Android 앱

## 웹에서 검수 한 건 분석

1. 앱에서 대여 또는 반납 사진을 등록한다.
2. 같은 계정으로 웹에 로그인하고 해당 **검수 ID**의 상세 화면에서 **검출**을 누른다. 직원 계정은 검수 목록의 모든 건을 처리할 수 있다.
3. **분석 완료**가 표시되면 결과 사진과 품목 수량, VR 자산 태그를 확인한다. 앱에서도 같은 ID의 결과를 조회할 수 있다.

웹 검출은 공식 YOLOv5s ONNX 모델을 서버에서 실행한다. 서버에 모델이 없으면 GitHub에서 한 번 내려받아 파일 크기와 SHA-256을 확인한다. 외부 다운로드가 제한된 서버에서는 [공식 릴리스 모델](https://github.com/ultralytics/yolov5/releases/tag/v7.0)의 `yolov5s.onnx`를 미리 배치한다. 기본 위치는 `Edge_System/.edge-runtime/yolov5s.onnx`이고, `DJANGO_INSPECTION_MODEL`로 지정할 수 있다. VR 태그 분석에는 기존 형식의 자산 등록 파일이 필요하다. 기본 위치는 `Edge_System/vr_assets.local.json`이고, `DJANGO_INSPECTION_VR_REGISTRY`로 지정할 수 있다.

서버 Python에서 `cv2`와 NumPy를 가져올 수 있어야 한다. PythonAnywhere에서 시스템 OpenCV를 쓰는 경우 서버 가상환경에 시스템 패키지를 노출한다. 시스템 OpenCV가 없으면 `Service_System/requirements-detection.txt`의 패키지를 설치한다.

## Windows PC 워커로 검수 한 건 분석

1. 사진을 등록한 뒤 웹이나 앱에서 **검수 ID**를 확인한다.
2. 64비트 Windows에서 [검출 실행.cmd](Edge_System/검출%20실행.cmd)를 더블클릭한다. 첫 실행에는 인터넷 연결이 필요하다. 실행 환경이 없으면 Python과 YOLO CPU 패키지를 준비하며, 공식 YOLOv5s 모델이 없으면 내려받아 SHA-256을 확인한다.
3. **검수 ID**와 서버의 **직원 계정**을 입력하고 **검출 시작**을 누른다. 완료되면 **웹에서 결과 열기**를 누르거나 앱에서 같은 ID를 조회한다.

기본 서버는 PythonAnywhere다. 서버에는 지정 ID를 가져가는 `POST /api_root/return-inspections/<id>/claim/` 경로가 배포돼 있어야 한다. 대기 중인 검수만 처리한다. 직원 계정 비밀번호와 Edge 토큰은 실행 중에만 사용한다. 개발자가 로컬 Django와 연결할 때는 런처를 시작하기 전에 `EDGE_SERVER_URL`을 로컬 서버 주소로 지정할 수 있다.

## 로컬 Django 실행

Windows PowerShell에서 저장소 루트를 기준으로 실행한다. Python 3.14를 사용한다.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r Service_System/requirements.txt
.\.venv\Scripts\python.exe -m pip install -r Service_System/requirements-detection.txt
Set-Location Service_System
..\.venv\Scripts\python.exe manage.py migrate
..\.venv\Scripts\python.exe manage.py createsuperuser --username reviewer5716
..\.venv\Scripts\python.exe manage.py runserver 127.0.0.1:8000
```

1. 앱의 **대여**에서 새 대여 번호로 사진을 올린다. API로는 `POST /api_root/return-inspections/checkout/`에 대여 번호 `loan`과 `photo`를 보낸다.
2. [웹 검수 목록](http://127.0.0.1:8000/inspection-results/)에서 대여 상세를 열고 **검출**을 누른다. 검수 변경 권한이 있는 직원이 실물 수량을 확인한 뒤 **대여 확정**을 누른다.
3. 앱의 **반납**에서 같은 번호로 사진을 올린다. API는 `POST /api_root/return-inspections/`를 사용한다. 웹에서 **검출**을 누르고 대여 확정 수량과 대조한 뒤 **반납 확정**을 누른다.

초기 재고는 `Service_System/blog/inventory.json`에 품목별 10개로 정의한다. 마이그레이션 `0010`이 초기 재고를 읽고, 실제 가용 재고는 Django DB의 JSON 필드에서 확정 기록과 같은 트랜잭션으로 갱신한다. 웹 상세와 목록에서 가용 재고를 확인할 수 있으며 인증된 `GET /api_root/return-inspections/inventory/`로도 조회할 수 있다. 새 대여 번호는 대여 1회와 전량 반납 1회를 지원한다. 기존 반납 기록은 기존 방식으로 계속 조회하고 확정할 수 있다.

API 클라이언트는 세션 또는 `Authorization: Token <token>`을 사용한다. 토큰은 `/api-token-auth/`로 발급할 수 있다.

## 개발용 Edge 명령 실행

서버를 켜고 대여 또는 반납 사진을 먼저 등록한다. PowerShell에서 저장소 루트를 기준으로 실행한다. 사전학습 가중치 `yolov5s.pt`를 `Edge_System/YOLOv5/`에 두고, 대상 Django 서버의 직원 계정에서 발급한 토큰을 입력한다.

```powershell
python -m venv venv-edge
.\venv-edge\Scripts\python.exe -m pip install -r Edge_System/YOLOv5/requirements.txt
$env:EDGE_TOKEN = [System.Net.NetworkCredential]::new('', (Read-Host 'Edge token' -AsSecureString)).Password
try {
    .\venv-edge\Scripts\python.exe .\Edge_System\return_worker.py --verify-auth
} finally {
    Remove-Item Env:EDGE_TOKEN -ErrorAction SilentlyContinue
}
```

워커는 검수 대기 한 건을 선점하고, 원본에서 YOLOv5로 노트북·키보드·마우스를 검출한다. 같은 사진에서 등록된 VR 자산 QR을 읽어 검출 결과와 함께 같은 검수 ID에 게시한다. Django 로그인 후 `http://127.0.0.1:8000/inspection-results/`에서 결과를 확인한다. 클라우드에서 처리할 때는 워커에 `--server 'https://dbrwogud46.pythonanywhere.com'`을 추가한다.

### VR 자산 태그 등록과 오프라인 검증

저장소 루트에서 QR이 선명하게 보이는 사진으로 자산을 등록한다. 아래는 제공된 `test/vr1.jpg`를 사용하는 예다. 등록과 오프라인 분석은 서버 인증값 없이 실행할 수 있다.

```powershell
.\venv-edge\Scripts\python.exe .\Edge_System\return_worker.py --register-vr VR-01 --photo .\test\vr1.jpg
.\venv-edge\Scripts\python.exe .\Edge_System\return_worker.py --photo .\test\vr1.jpg
```

QR 값은 SHA-256으로 비교하고 로컬 등록 파일 `Edge_System/vr_assets.local.json`에는 자산 ID와 해시를 저장한다. 새 Edge PC에서는 자산 등록을 다시 실행하거나 해당 로컬 파일을 복사한다. 웹과 API는 내부 자산 ID와 QR 위치를 표시한다. 읽을 수 없거나 등록되지 않은 QR은 실물 확인 대상으로 표시하며 반납과 재고 처리는 관리자가 확인한 수량으로 진행한다.

## Android 빌드

저장소 루트에서 아래 명령을 실행하거나 Android Studio에서 `Client_System`을 연다. `photoBlogUrl`을 생략하면 에뮬레이터에서 PC의 로컬 서버(`http://10.0.2.2:8000`)를 사용한다.

```powershell
Set-Location Client_System
.\gradlew.bat :app:assembleDebug '-PphotoBlogUrl=https://dbrwogud46.pythonanywhere.com'
```

## 실행 설정

- Django는 `DJANGO_DEBUG`, `DJANGO_ALLOWED_HOSTS`(쉼표 구분), `DJANGO_SECRET_KEY`를 읽는다. 로컬 기본값은 개발 모드다. `DJANGO_DEBUG=False`로 실행할 때 비밀 키와 서비스 호스트를 환경 변수로 지정한다.
- 기존 Edge 게시 흐름은 `PHOTOBLOG_URL`(기본 `http://127.0.0.1:8000`), `PHOTOBLOG_USERNAME`, `PHOTOBLOG_PASSWORD`를 사용한다.

## PythonAnywhere에서 새 폴더 구조로 전환

기존 서비스를 이 구조로 배포할 때는 다음 경로를 함께 전환한다. 서비스 URL과 API URL은 그대로 사용한다.

| 설정 | 저장소 체크아웃 기준 경로 |
| --- | --- |
| Web 탭 소스 코드·작업 디렉터리, WSGI의 Python 검색 경로 | `Service_System/` |
| WSGI Django 설정 모듈 | `mysite.settings` |
| `/static/` 매핑 | `Service_System/staticfiles/` |
| `/media/` 매핑 | `Service_System/media/` |

전환 전에 운영 SQLite와 업로드를 일관된 상태로 백업하고 기존 `db.sqlite3`와 업로드 미디어를 새 Django 폴더로 이관한다. 새 위치에서 기존 가상환경으로 `manage.py migrate`, `manage.py check`, `manage.py collectstatic --noinput`을 실행한 뒤 Web 탭에서 다시 로드한다. 기존 WSGI의 비밀 키와 호스트 설정은 실행 환경에서 공급한다.

## 서버 테스트

`Service_System`에서 `..\.venv\Scripts\python.exe manage.py test`를 실행한다.
