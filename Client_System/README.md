# PhotoViewer

공용장비 반납 검수 Android 앱. 반납 사진을 촬영하거나 갤러리·파일에서 JPEG, PNG, WebP를 선택해 같은 검수 API에 등록한다. 로그인한 검수 목록에서 대여 번호나 검수 ID로 검색하고, 항목을 눌러 결과 또는 원본 사진을 확인한다.

에뮬레이터 빌드의 기본 서버 주소는 `http://10.0.2.2:8000`이다. 다른 포트나 PythonAnywhere를 사용하면 빌드 시 `-PphotoBlogUrl=<서버 주소>`를 지정한다.

Android Studio에서는 `Client_System`을 연다. PowerShell에서는 이 폴더에서 `.\gradlew.bat :app:assembleDebug`를 실행한다.
