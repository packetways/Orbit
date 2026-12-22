# 가짜 백엔드 (`frontend/mock/`)

[docs/api.md](../../docs/api.md) 초안과 같은 주소에 같은 JSON으로 답하는 작은 서버다. 3D를 실제로 만들지는 않는다. 사진을
받으면 미리 만든 예제 결과 하나를 돌려준다. 그래서 GPU나 Django 없이도 휴대폰 화면을 끝까지 만들고 시험할 수 있다.

## 두 가지 개념

- **올리고 나서 주기적으로 묻기(폴링).** 사진은 `POST /api/v1/jobs/photo` 한 번으로 올린다. 3D를 만드는 데 10초 넘게
  걸리므로, 서버는 그동안 연결을 붙잡지 않고 작업 번호만 바로 돌려준다. 그 뒤 화면이 1초마다
  `GET /api/v1/jobs/{번호}`로 상태를 묻고, `done`이나 `failed`가 오면 멈춘다. 서버가 먼저 알려 주는 방식(SSE,
  WebSocket)보다 단순하다. 휴대폰 연결이 잠깐 끊겨도 다음 물음에서 이어진다.
- **가짜 서버로 먼저 만드는 이유.** 약속(api.md)만 같으면 화면과 백엔드를 따로, 동시에 만들 수 있다. 실패나 긴
  대기열처럼 진짜 서버에서는 일부러 만들기 어려운 경우도 마음대로 만들어 화면을 시험할 수 있다. 진짜 백엔드가
  준비되면 화면은 주소만 바꾼다. 같은 점검(`check.py`)을 진짜 서버에도 돌려 약속을 지키는지 확인한다.

## 해 보기

```powershell
# 1. 예제 목록 만들기 (한 번만). results/outputs의 결과 40개, GLB, 비슷한 물체 목록을 frontend/samples/mock/catalog.json에 적는다
.\.venv\Scripts\python.exe frontend\mock\prepare.py
# 2. 서버 켜기 (표준 라이브러리만 쓴다)
.\.venv\Scripts\python.exe frontend\mock\server.py               # http://localhost:8797 (화면은 /app/)
.\.venv\Scripts\python.exe frontend\mock\server.py --video       # 동영상도 받는다. 먼저 아래 "동영상도 받기"의 장면 만들기
# 3. 다른 창에서 흐름 점검: 올리기 → 대기 → 처리 중 → 완료 → 파일 → 비슷한 물체 → 오류들
.\.venv\Scripts\python.exe frontend\mock\check.py
```

- 결과 파일(.ply 등)은 복사하지 않고 있는 자리에서 읽는다. `catalog.json`에 적힌 파일만 내준다.
- 프런트만 따로 받은 경우([packetways/Orbit-frontend](https://github.com/packetways/Orbit-frontend)): 결과는 Orbit 폴더에 있으므로
  세 파일 모두 `--root <Orbit 폴더>`를 붙인다. 예: `python mock\prepare.py --root ..\Orbit`, `python mock\server.py --root ..\Orbit`.
  `--root`를 빼면 이 폴더 바로 위 폴더를 쓴다(Orbit 안에서는 Orbit 폴더 그 자체).
- 내려받을 메시는 `scripts/gs_to_mesh.py`의 `tsdf --resolution 128`과 `decimate --faces 20000`으로 만든 C + 색
  메시다(`results/outputs/mesh_demo`). 색 있는 Draco GLB와 3D 프린터용 STL(mm, 가장 긴 변 100 mm) 두 개다. 없으면 그
  예제의 `mesh`가 `null`이다.
- 비슷한 물체는 `scripts/similar.py build`로 만든 DB(`results/outputs/embeddings/demo94.npz`)가 있으면 진짜
  코사인 유사도를 쓴다. 없으면 같은 종류(`food-`, `fur-` 등)끼리 높게 나오는 대신 값이다.
- `frontend/samples/`는 git에 올라가지 않는다. 결과 파일은 저장소에 없고, 유사도 목록은 각자 받은 DINOv3로 만든 것이기
  때문이다. 사용자 사진 폴더(`results/outputs/app`)는 `prepare.py`가 거부한다.
- 같은 와이파이의 휴대폰에서 열려면 `--lan`을 붙인다. Windows가 방화벽 허용을 한 번 묻는다.

## 동영상도 받기 (`--video`, 12/22)

`--video`로 켜면 `video_worker`가 `ready`가 되고 `/api/v1/jobs/video`를 받는다. 어떤 동영상을 올려도 미리 만든 장면 하나를
돌려준다. 단계는 프레임 뽑기 4초 → 카메라 위치 찾기 12초 → 3D 학습 20초 → 저장 3초다(진짜는 5~15분). `--video`가 없으면
지금 백엔드처럼 `disabled`와 501이라, 두 경우의 화면을 다 볼 수 있다.

장면은 진짜 학습 결과로 한 번 만들어 둔다. Node.js와 `@playcanvas/splat-transform`(MIT)이 필요하다.

```powershell
.\.venv\Scripts\python.exe frontend\mock\prepare_video.py --ply <학습 결과.ply> --recon <카메라 찾기 결과 폴더> --licenses <모델 라이선스 폴더> --seconds 921
```

- `frontend/samples/mock/video/`에 `scene.sog`(30만 개, 4.3 MB), `scene.json`, `thumb.jpg`와 모델 사용 고지·라이선스 두 개를 둔다.
  이 폴더도 git에 올라가지 않는다. 장면에는 LoopMap의 비상업 조건이 붙으므로, 옮길 때는 고지와 라이선스를 함께 옮긴다.
- 하는 일: 카메라들이 바라본 점을 원점으로 옮기고 똑바로 세운 뒤(좌표 약속은 api.md 6절), 카메라 거리의 15배 밖과 거의 투명한
  가우시안을 버리고, 30만 개와 구면 조화 2차로 줄여 `.sog`로 쓴다. 원본 100만 개 248 MB가 4.3 MB가 된다.
  다른 크기는 `--gaussians`, `--harmonics`로 만든다.

### 장면 크기를 30만 개로 정한 까닭 (12/22)

같은 원본에서 만든 장면을 두 가지로 비교했다. 첫째는 학습에 쓰지 않은 동영상 장면 30장을 같은 카메라로 그려 진짜 장면과 잰 값,
둘째는 화면의 뷰어에서 같은 시점 15곳(컴퓨터 11, 휴대폰 4)을 찍어 줄이기 전과 잰 값이다.

| 장면 | 크기 | 진짜 장면과 PSNR / SSIM / LPIPS | 뷰어에서 줄이기 전과 PSNR / LPIPS | 느린 4G 첫 장면 |
|---|---|---|---|---|
| 줄이기 전(88.8만 개, 3차) | 14.7 MB | 24.81 / 0.810 / 0.237 | - | 재지 않음 |
| 50만 개, 2차 | 7.0 MB | 23.14 / 0.754 / 0.314 | 29.0 / 0.106 | 36.5초 |
| **30만 개, 2차 (지금)** | 4.3 MB | 22.64 / 0.723 / 0.364 | 27.5 / 0.154 | 23.0~23.5초 |
| 30만 개, 1차 | 4.0 MB | 22.04 / 0.710 / 0.381 | 26.1 / 0.174 | 21.1~21.4초 |

화면에서 나란히 보면 30만 개는 첫 시점에서 50만 개와 거의 같고, 가까이 가거나 뒤 건물을 볼 때 조금 더 무르다. 눈에 띄는 차이가
아니라서 받는 시간을 13초 줄이는 쪽을 골랐다. 수치로는 여전히 50만 개보다 낮다(진짜 장면과의 PSNR 평균 0.5 dB). 구면 조화를
1차로 더 줄이면 0.3 MB를 아끼는 대신 차이가 1.1 dB로 커져서 2차를 남겼다.
동상 장면 하나로만 본 결과다.

## 흉내 내는 것

| 주소 | 하는 일 |
|---|---|
| `GET /api/v1/health` | `{"photo_worker": "ready", "mock": true}`. `--warmup 30`이면 켠 뒤 30초 동안 `warming_up` |
| `POST /api/v1/jobs/photo` | 파일 앞부분으로 JPG·PNG·WEBP인지 보고, 크기를 본 뒤 버린다(저장하지 않는다). 예제 이름과 같은 파일(예: `food-avocado.webp`)이면 그 예제를, 아니면 파일 내용으로 하나를 고른다. 같은 사진은 늘 같은 결과다 |
| `POST /api/v1/jobs/video` | `--video`일 때만. MP4·MOV인지 앞부분만 보고 버린다(200 MB까지, 기다리는 것 2개까지). 길이는 보지 않는다(화면이 먼저 막는다) |
| `GET /api/v1/jobs/{번호}` | 작업자 하나가 차례로 처리하는 것처럼 시계로 계산한다. `queued`(순번, 어림 대기 시간) → `running`(`find_object` 1초 → `generate` 4초, quality는 8초 → `fit_camera` 2초 → `saving` 1초) → `done`. `--speed 0.2`면 다섯 배 빠르다 |
| `GET /api/v1/jobs/{번호}/similar?limit=5` | 미리 계산한 상위 목록. 끝나기 전에는 409 `not_ready` |
| `/media/jobs/{번호}/...`, `/media/catalog/demo/...` | 결과 파일과 추천 물체의 파일 |
| 그 밖의 주소 | `frontend/` 아래 파일(예: `/viewer/demo.html`). 폴더 주소는 그 폴더의 `index.html`을 연다. 휴대폰 화면은 `/app/`([frontend/app](../app/README.md))이다. 화면과 API가 같은 주소라 CORS가 필요 없다 |

실패를 보려면:

- 파일 이름에 `no_object`나 `fail`이 들어 있거나, 폼 필드 `mock_outcome=no_object|failed`, 또는 올리는 주소에
  `?mock=no_object|failed`를 붙인다. 작업이 진짜처럼 `failed`와 `error`로 끝난다.
- 사진이 아닌 파일이나 아이폰 HEIC는 400 `bad_file`, 60 MB를 넘으면 413 `too_large`다.
- 기다리는 작업이 `--queue-max`(기본 20)개면 503 `queue_full`이다.

## 초안(api.md)에 더한 것

- 결과의 `mesh`: 내려받을 파일 두 개. `glb`(색 있음, Draco)와 `stl`(3D 프린터용, mm). 지시 12에서 더했고 api.md에도
  적었다. 이 둘은 `Content-Disposition: attachment`로 보내서, 링크를 누르면 화면에 열리지 않고 파일로 저장된다.
- 비슷한 물체의 `camera_url`: 누르면 그 물체를 사진 방향에서 보여 주려고 더했다. api.md에도 적었다.
- 값이 틀린 필드(`mode` 등)는 400 `bad_request`, `--video` 없이 동영상을 올리면 501 `not_implemented`로 답한다. 둘 다
  진짜 백엔드와 맞출 것이다(api.md의 "정할 것").

## 진짜 백엔드로 바꿀 때

화면은 API 주소 하나만 바꾼다. 같은 점검을 진짜 서버에도 돌린다. `--real`은 일부러 실패시키는 단계를 건너뛴다.

```powershell
.\.venv\Scripts\python.exe frontend\mock\check.py --base http://<백엔드 주소> --real
```

화면을 다른 주소에서 띄우면(예: Vite 개발 서버), 백엔드가 그 주소를 CORS로 허용해야 한다. 가짜 서버에서는
`--allow-origin http://localhost:5173`처럼 정확한 주소를 준다(`*`는 쓰지 않는다).
