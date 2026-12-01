# 모바일 / Android 확인 비서 앱 (CELL-216)

Ping-Pong에서 사람이 해야 하는 확정을 휴대폰에서 끝내는 앱입니다. Agent끼리 주고받은 대화를 채팅방처럼 보여 주고, 대화 속 확인 카드에서 처리·고쳐서 처리·버리기를 고릅니다. 설계 v0.1(기능 FN-MO-01~10, 화면 M-01~07·T-01)은 [설계 캔버스](https://claude.ai/artifact/MWuKdXPTMa3Sf3V6nhfoZL)에 있습니다.

- 원칙은 웹과 같습니다. Agent는 제안만 하고, 실행은 사람이 자기 로그인으로 확정할 때 BE가 합니다.
- 업로드·격자·갭 분석·집계 화면은 웹에 둡니다. 앱의 "웹에서 열기"가 그 버전 작업 공간을 엽니다.
- Android만 만듭니다. 휴대폰과 태블릿을 함께 지원하고, 화면 폭이 840px 이상이면 목록과 대화방을 두 칸으로 둡니다.

## 기술

| 항목 | 선택 | 이유 |
| --- | --- | --- |
| 화면 | React 19.3 · Vite 8.3 · TypeScript 7.0 · React Router 8.5 | 웹 FE(`design-fe/`)와 같은 버전 |
| 앱 껍데기 | Capacitor 8.6 | 웹 코드로 Android 앱. 네이티브 HTTP(`CapacitorHttp`)를 써서 BE CORS를 바꾸지 않음 |
| 디자인 | 웹 `app.css` 토큰 그대로 | 그린 #3A744C(주 동작), 세이지, 테라코타 #D97656(확인 필요), 명조 워드마크, 마스코트. 라이트·다크 |
| 로그인 | 시스템 브라우저 Google 로그인 → 딥링크 코드 → 앱 토큰 | Google은 앱 안 WebView 로그인을 막는다. BE API-MO-01~04 |
| 푸시 | FCM (`@capacitor/push-notifications`) | AX 알림 중계기가 보낸다. Firebase 설정이 없으면 20초마다 다시 묻기로 대신 |

## 실행

Node 24 이상, JDK 21, Android SDK(platform 36, build-tools 36)가 필요합니다.

```sh
cd mobile
npm ci
npm run dev          # 브라우저에서 화면 확인(http://localhost:5173). Capacitor 기능은 꺼진다
npm run test:ci      # 시험 + 커버리지(문장·줄·함수 80%, 분기 70% 미만이면 실패)
npm run build        # 타입 검사 후 dist/

export ANDROID_HOME=~/Library/Android/sdk      # Homebrew면 /opt/homebrew/share/android-commandlinetools
VITE_DEV_LOGIN=on npm run android:apk          # android/app/build/outputs/apk/debug/app-debug.apk
adb install -r android/app/build/outputs/apk/debug/app-debug.apk
```

빌드 환경변수(선택):

| 변수 | 뜻 | 기본 |
| --- | --- | --- |
| `VITE_CELLSURE_API` | BE API 주소 | `http://10.0.2.2:8080/api/v1`(에뮬레이터에서 맥의 localhost) |
| `VITE_CELLSURE_WEB` | 웹 FE 주소(웹에서 이어 보기) | `http://10.0.2.2:5173` |
| `VITE_DEV_LOGIN` | `on`이면 시연 APK에도 개발용 로그인(app_user_id) | 개발 서버에서만 보임 |
| `VITE_PUSH` | `on`이면 FCM 푸시를 켠다. `android/app/google-services.json`이 있어야 한다 | 꺼짐 |

서버 주소는 로그인 화면의 "서버 주소"와 설정 화면에서도 바꿀 수 있습니다. 실제 휴대폰은 같은 와이파이의 맥 IP(예: `http://192.168.0.10:8080/api/v1`)를 씁니다.

### 로컬 BE로 시연하기(Google 없이)

```sh
# be/cellsure: 개발 헤더를 켜면 API-MO-04(개발용 앱 토큰)가 열린다. 운영에서는 끈다
CELLSURE_DEV_USER_HEADER=true ./gradlew bootRun
```

앱 로그인 화면 → "서버 주소 · 개발용 로그인" → app_user_id를 넣고 들어갑니다. Google 로그인은 BE의 Google 리디렉션 주소가 등록된 배포 BE(https)에서 됩니다.

### 푸시 켜기

1. Firebase 프로젝트에 Android 앱(`com.g1_3.cellsure`)을 추가하고 `google-services.json`을 `android/app/`에 둔다(커밋하지 않음, `.gitignore`).
2. `VITE_PUSH=on npm run android:apk`로 다시 빌드한다.
3. AX 알림 중계기에 서비스 계정 JSON 경로를 준다: `FCM_SERVICE_ACCOUNT=/경로/service-account.json python -m cellsure_ax.notify_relay`(`ai-data/a2a` 20장).

잠금 화면 문구는 "확인할 게 1건 있어요"와 업무 건 이름까지만 씁니다. 금액·소명·사유는 넣지 않습니다.

## 구조

| 경로 | 내용 |
| --- | --- |
| `src/api/` | 봉투 처리(웹 FE `client.ts`와 같은 규칙)와 API ID별 호출. 앱 토큰은 `Authorization: Bearer` |
| `src/app/` | 세션(로그인·토큰 저장), 푸시, 화면 경로, Capacitor 포장(`native.ts`), 테마 |
| `src/domain/thread.ts` | 대화방 규칙: 시간순 합치기, 확인 카드 문구(첫 단추는 제안이 하는 일), 제목·시각·푸시 링크 |
| `src/screens/` | M-01 로그인, M-02 목록, M-03 대화방·M-04 고쳐서 처리, M-07 설정 |
| `android/` | Capacitor가 만든 네이티브 프로젝트. 딥링크 `cellsure://auth`, 앱 아이콘(마스코트) |

## 쓰는 BE API

| ID | 경로 | 쓰는 곳 |
| --- | --- | --- |
| API-MO-01 | `GET /auth/mobile/start` | 로그인 시작(시스템 브라우저) |
| API-MO-02 | `POST /auth/mobile/token` | 딥링크 코드 → 앱 토큰 |
| API-MO-03 | `DELETE /auth/mobile/token` | 로그아웃(기기 등록도 지움) |
| API-MO-04 | `POST /auth/mobile/dev-token` | 개발용 로그인 |
| API-MO-05·06 | `PUT·DELETE /devices/current` | 푸시 기기 등록·해제 |
| API-AUTH-03 | `GET /me` | 이름·역할 |
| API-AX-13·14 | `GET /agent-threads`, `GET /agent-threads/{version\|cycle}/{id}` | 대화방 목록·대화방 |
| API-AX-03~05 | `GET /agent-proposals/{id}`, `POST …/confirm`, `POST …/discard` | 확인 카드 |

API-MO·AX-12~14는 CELL-216에서 새로 만든 것이라 OpenAPI 반영은 PM 검토 뒤입니다.
