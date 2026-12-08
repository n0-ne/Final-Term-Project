# 공용장비 반납 검수 서버
by kiokahn@khu.ac.kr

Django와 Django REST framework로 반납 사진 등록, Edge 분석 결과 게시, 결과 조회를 제공한다.

## 가상환경

Django 프로젝트를 위한 가상환경 생성
```bash
mkdir web-blog
cd mysite
python3 -m venv ./venv
source ./venv/bin/activate # for linux or macos
./venv/bin/activate.ps1 # for windows PowerShell
./venv/bin/activate.bat # for windows CMD
```

MS Windows PowerShell을 사용 할 경우, 실행 정책 보호를 해제 하기위해 PowerShell을 관리자모드로 실행하여 아래를 실행합니다.
```bash
Set-ExecutionPolicy Unrestricted
```

실행 후 프로프트 확인 필요
```
(venv)$
```

## 라이브러리 설치
```bash
pip install -r requirements.txt
```

## DB 마이그레이션
```bash
python manage.py migrate
```

## 관리자 계정 생성
```bash
python manage.py createsuperuser
```

## 서버 실행
```bash
python manage.py runserver
```

## 화면과 API

- `/`에서 `/inspection-results/`로 이동한다. 로그인하면 본인이 등록한 검수 건과 처리 상태를 볼 수 있다.
- 검수 메모 편집은 Django 관리자에 등록된 반납 검수 건에서 수행한다. 관리자 권한이 있는 사용자는 웹 상세의 편집 링크로 이동할 수 있다.
- Android는 `/api_root/return-inspections/`에서 사진을 등록하고 검수 목록·상세를 조회한다. Edge 워커는 같은 API의 선점·원본 조회·결과 등록 경로를 사용한다.
