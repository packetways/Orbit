# 휴대폰 화면 v1 (`frontend/app/`)

사진 한 장을 올려 3D를 만들고, 비슷한 물체를 보고, 3D 파일을 내려받는 화면이다. 휴대폰 세로 화면을 기본으로 하고, PC에서는
가운데에 휴대폰 폭으로 보인다. Vue 3.5.47을 빌드 없이 쓴다. 서버와는 [docs/api.md](../../docs/api.md) 약속대로만 말하므로
[가짜 백엔드](../mock/README.md)와 진짜 백엔드에 똑같이 붙는다.

![화면 다섯 개: 올리기, 기다리기, 결과, 비슷한 물체 보기, 실패](../../results/grids/app/app_v1.jpg)

## 해 보기

```powershell
.\.venv\Scripts\python.exe frontend\mock\prepare.py   # 한 번만 (예제 목록)
.\.venv\Scripts\python.exe frontend\mock\server.py    # 그다음 브라우저로 http://localhost:8797/app/
```

가짜 서버가 화면 파일도 같이 내주므로 화면과 API가 같은 주소다. CORS 설정이 필요 없다.

주소 뒤에 붙이는 시험용 값:

| 값 | 하는 일 |
|---|---|
| `?mock=no_object` 또는 `?mock=failed` | 가짜 서버에서 작업이 실패로 끝난다. 실패 화면을 볼 때 |
| `?mode=quality` | 품질 모드로 올린다. 없으면 서버 기본(빠른 모드) |
| `?api=http://<주소>:<포트>` | 다른 주소의 API에 붙는다. 그 서버가 이 화면의 주소를 CORS로 허용해야 한다 |

## 화면과 부품

화면은 셋이다. 주소의 `#/job/<작업 번호>`로 어느 작업을 보는지 안다. 그래서 새로 고치거나 뒤로 가기를 해도, 휴대폰이 카메라
앱을 다녀오며 탭을 다시 불러도, 사진을 올린 뒤라면 작업을 이어서 묻는다. 고르기만 하고 올리기 전이었다면 사진은 다시 골라야
한다.

| 파일 | 하는 일 |
|---|---|
| `index.html` | import map(vue, three, spark)과 `#app` 자리 |
| `app.js` | `App`: 모든 상태를 한곳에 둔다. 화면 고르기, 주소 맞추기, 1초마다 상태 묻기(폴링) |
| `api.js` | 서버와 말하는 유일한 파일. 서버 주소(`API_BASE`), 오류 모양 맞추기, 파일 주소 잇기 |
| `app.css` | 모양. 색은 맨 위 변수(`--accent` 등)에만 있다 |
| `components/UploadScreen.js` | ① 사진 고르기·카메라로 찍기 → 미리 보기 → 3D 만들기. 동영상은 "준비 중" |
| `components/ProgressScreen.js` | ② 대기 순번·어림 시간, 처리 중이면 경과 초. 실패도 이 화면에 서버 문장으로 보인다 |
| `components/StageSteps.js` | ②의 단계 4개(물체 찾기 → 3D 만들기 → 카메라 맞추기 → 저장) |
| `components/ResultScreen.js` | ③ 아래 셋을 묶는다. 무엇을 3D로 보일지(내 결과 / 고른 비슷한 물체) 정한다 |
| `components/ViewerPane.js` | 3D 보기. [`viewer.js`](../viewer/README.md)를 고치지 않고 감싼다 |
| `components/SimilarList.js` | 비슷한 물체 5개. 가장 높은 유사도가 `NO_MATCH_BELOW`(0.2) 아래면 "비슷한 물체 없음" |
| `components/DownloadPanel.js` | 내 결과의 GLB(색 있음)와 STL(3D 프린터) 내려받기 |
| `components/ErrorNotice.js` | 오류 상자. 문장은 서버의 `error.message`를 그대로 보인다 |

상태 흐름:

```
upload ─사진 고름─▶ upload(미리 보기) ─3D 만들기(POST)─▶ progress ─done─▶ result ─카드 누름─▶ result(그 물체)
  ▲  └ 올리기 오류(400·413·503)는 upload에 그대로 보임            │                    ◀─내 결과로─┘
  └──────── 다른 사진 / 새 사진 / 처음으로 / 뒤로 가기 ◀─ failed ─┘
```

## Vue를 빌드 없이 쓰는 방식

- **반응형 상태:** `reactive()`로 만든 객체의 값을 바꾸면, 그 값을 쓰는 화면 부분만 Vue가 알아서 다시 그린다. 폴링 응답으로
  `job.queue_position`이 2에서 1로 바뀌면 "2번째"가 "다음 차례"가 된다. 화면(DOM)을 직접 고치는 코드가 없다.
- **부품(컴포넌트):** 화면 조각 하나를 템플릿, 상태, 동작으로 묶은 것이다. 위에서 값을 props로 받고, 일이 생기면 이벤트(emit)로
  위에 알린다. `SimilarList`는 목록을 받고, 카드를 누르면 `pick`을 알린다. 상태를 바꾸는 것은 `App`뿐이다.
- **빌드 없이:** `.vue` 파일 대신 `template` 문자열을 가진 JS 파일로 부품을 쓴다. 브라우저가 템플릿을 해석하므로 해석기가 든
  Vue 파일(180 KB)을 받는다. 장점은 Node.js·Vite가 없고, 고치면 새로 고침만 하면 되고, 인터넷이 막힌 시연장에서도 돈다는 것이다.
  단점은 편집기가 템플릿 문자열을 잘 검사하지 못하고, TypeScript와 핫 리로드가 없다는 것이다.
- **3D 객체는 반응형 밖:** three.js와 Spark 객체를 Vue 상태에 넣으면 Vue가 감시용 Proxy로 감싸서 매 프레임이 느려지거나 깨질 수
  있다. `ViewerPane` 안의 보통 변수로 두고, 모델·카메라 주소(props)만 지켜본다. 뷰어는 하나만 만들어 비슷한 물체를 눌러도
  `load`만 다시 부른다(휴대폰은 WebGL을 몇 개까지만 허용한다). 빨리 여러 번 누르면 마지막 것만 연다.

## 직접 바꿔 볼 곳

- 문장: 각 `components/*.js`의 `template`.
- 색과 크기: `app.css` 맨 위 변수, `.viewer`의 높이(`52dvh`).
- 서버 주소와 묻는 간격: `api.js`의 `API_BASE`, `app.js`의 `POLL_MS`(1초), `SIMILAR_COUNT`(5).
- "비슷한 물체 없음" 기준: `components/SimilarList.js`의 `NO_MATCH_BELOW`(0.2).
- 화면을 고칠 때는 `index.html`의 `vue`를 `../vendor/vue/vue.esm-browser.js`(개발용, 경고가 보임)로 바꿨다가 끝나면 되돌린다.

## 시험한 것 (12/12, PC 브라우저를 휴대폰 크기 375×812로)

- 올리기 → 대기열 "2번째, 약 13초 뒤 시작" → 처리 중 단계 → 결과까지 11초(가짜 서버, 빠른 모드 8초).
- 결과의 3D, 비슷한 물체 5개, 카드를 누르면 같은 뷰어에 그 물체, "내 결과로 돌아가기". 카드 셋을 50 ms 간격으로 눌러도
  마지막 것(fig-knight)이 열렸다. WebGL 캔버스는 늘 하나였고, 처음 화면으로 가면 0개가 됐다.
- GLB·STL 링크: `download` 속성, 서버는 `Content-Disposition: attachment`와 맞는 형식·크기를 줬다.
- 새로 고침하면 같은 작업의 결과가 다시 열리고, 뒤로 가기는 처음 화면으로 간다.
- `?mock=no_object`: "만들지 못했어요"와 서버 문장, "다른 사진 올리기". 사진이 아닌 파일: 처음 화면에 400 문장.
- 아보카도처럼 가장 높은 유사도가 0.08인 예제는 "비슷한 물체 없음".
- 콘솔: 시연용 Vue로 연 화면에서 정상 흐름 동안 메시지가 없었다. 일부러 틀린 파일을 올리면 브라우저가 400 응답을 콘솔에
  한 줄 적는다(화면 오류가 아니다). Windows에서는 three.js 셰이더 경고(X3203)가 가끔 한 줄 나온다.
- 진짜 휴대폰(터치, 카메라로 찍기, 아이폰 사진 형식)은 아직 재지 않았다.
