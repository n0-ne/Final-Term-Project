# 실행 명령 (Windows PowerShell, 저장소 루트)

## Django 로컬 서버

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r .\Service_System\requirements.txt -r .\Service_System\requirements-detection.txt
.\.venv\Scripts\python.exe .\Service_System\manage.py migrate
.\.venv\Scripts\python.exe .\Service_System\manage.py createsuperuser
.\.venv\Scripts\python.exe .\Service_System\manage.py runserver 127.0.0.1:8000
```

## PC Edge 검출

```powershell
& '.\Edge_System\검출 실행.cmd'
```

## Android 로컬 에뮬레이터 설치

```powershell
Set-Location .\Client_System
.\gradlew.bat :app:installDebug
```

## Android 클라우드 연결 앱 설치

```powershell
Set-Location .\Client_System
$serviceUrl = Read-Host '서비스 URL'
.\gradlew.bat :app:installDebug "-PphotoBlogUrl=$serviceUrl"
```

## 환경 변수

- `DJANGO_DEBUG`
- `DJANGO_ALLOWED_HOSTS`
- `DJANGO_SECRET_KEY`
- `DJANGO_INSPECTION_MODEL`
- `DJANGO_INSPECTION_VR_REGISTRY`
- `EDGE_SERVER_URL`
- `EDGE_TOKEN`
