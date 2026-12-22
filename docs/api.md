# 프런트-백엔드 API 약속 (초안)

> **초안이다. 확정이 아니다.** 프런트(휴대폰 브라우저 화면)와 백엔드(Django, GPU 작업자)가 주고받을 요청과 응답을
> 맞추려고 먼저 적었다. 두 사람이 함께 고친 뒤 확정한다. 아직 정하지 않은 곳은 **(정할 것)**으로 표시했고, 맨 끝에
> 모아 두었다. 숫자 중 재지 않은 것은 "어림"이라고 적었다.

## 1. 흐름

```
휴대폰 브라우저                         백엔드 (Django)                   GPU 작업자 (한 번에 한 개)
  사진 또는 동영상 올리기  ─ POST ─▶   작업 번호를 만들어 대기열에 넣음  ─▶  하나씩 꺼내 3D를 만듦
  1초마다 상태 묻기        ─ GET  ─▶   대기 순번 / 처리 중 / 완료 / 실패  ◀─  진행 단계, 결과 파일
  완료되면 3D 받기         ─ GET  ─▶   .ply 파일 주소
  비슷한 물체 묻기         ─ GET  ─▶   상위 5개 (이름, 썸네일, 3D 주소, 유사도)
```

사진 1장은 경량 Idol이, 동영상은 가우시안 스플래팅 복원이 처리한다. 프런트는 둘을 같은 "작업"으로 다룬다. 올리는
주소만 다르고, 상태와 결과의 모양은 같다.

## 2. 공통 약속

- 주소는 모두 `/api/v1/`로 시작한다.
- 응답은 JSON(UTF-8)이다. 시간 길이는 초 단위 숫자(`12.4`), 시각은 ISO 8601(`2026-12-16T14:03:12+09:00`)로 쓴다.
- 파일 주소(`url`)는 백엔드가 준 값을 그대로 쓴다. 프런트가 경로를 조립하지 않는다.
- 오류는 모두 같은 모양이다. `message`는 화면에 그대로 보여 줄 한국어 문장이다.

```json
{ "error": { "code": "no_object", "message": "사진에서 물체를 찾지 못했습니다. 물체 하나가 크게 나온 사진을 넣어 주세요." } }
```

| HTTP | `code` | 언제 |
|---|---|---|
| 400 | `bad_file` | 열 수 없는 파일 형식 |
| 413 | `too_large` | 파일이 상한보다 큼 |
| 404 | `not_found` | 없는 작업 번호 |
| 503 | `queue_full` | 대기열이 꽉 참 (상한은 정할 것) |
| 503 | `warming_up` | 서버가 켜진 직후 모델을 올리는 중 |
| 200 | `no_object`, `failed` | 작업 자체는 받았지만 처리하다 실패. 상태 응답의 `error`에 들어간다 (5번) |

## 3. 사진 올리기

`POST /api/v1/jobs/photo` — `multipart/form-data`

| 필드 | 값 | 기본값 | 설명 |
|---|---|---|---|
| `file` | JPG, PNG, WEBP | 필수 | 60 MB까지 |
| `mode` | `fast`, `quality` | `fast` | 6번의 모드 표 |
| `fit_camera` | `true`, `false` | `true` | 카메라를 사진에 맞출지 (6번) |
| `photo_kind` | `real`, `synthetic` | `real` | 휴대폰 사진은 `real`. 렌더나 생성 이미지는 `synthetic`(물체 둘레 여백만 다름) |

응답 `202 Accepted`:

```json
{ "job_id": "p_20261216_140312_a1b2", "kind": "photo", "status": "queued", "queue_position": 2,
  "created_at": "2026-12-16T14:03:12+09:00" }
```

**아이폰 사진 주의:** 서버는 HEIC를 열지 못한다(이미지 라이브러리에 HEIC 지원이 설치돼 있지 않다). 프런트가 JPEG로
바꿔 보내거나 서버에 HEIC 지원을 설치해야 한다. 아이폰 사파리는 파일 선택으로 올릴 때 보통 JPEG로 바꿔 주지만 아직
확인하지 않았다. 휴대폰 사진이 옆으로 누운 경우(EXIF 회전)는 서버가 바로 세운다.

**휴대폰에서 바로 찍기:** `<input type="file" accept="image/*" capture="environment">`면 카메라가 열린다. 이 방식은
HTTPS가 아니어도 된다(브라우저 안에서 카메라 화면을 직접 띄우는 방식은 HTTPS가 필요하다).

## 4. 동영상 올리기

`POST /api/v1/jobs/video` — `multipart/form-data`

| 필드 | 값 | 설명 |
|---|---|---|
| `file` | MP4, MOV | 200 MB, 60초까지 (12/22 프런트 제안) |

응답은 사진과 같은 모양이고 `"kind": "video"`, 작업 번호는 `v_`로 시작한다. 아래는 12/22 프런트 제안이고, 가짜 서버
(`server.py --video`)가 이대로 답한다. 백엔드 담당이 확정한다.

- **켜고 끄기:** `GET /api/v1/health`의 `video_worker`가 `disabled`가 아니면 화면이 동영상 버튼과 "사진이나 동영상" 문구를
  보인다. 받지 않을 때는 지금처럼 `disabled`와 501 `not_implemented`다.
- **상한:** 화면이 보내기 전에 형식·크기·길이를 먼저 보고 막는다(`frontend/app/api.js`의 `VIDEO_LIMIT`). 서버도 다시 본다:
  동영상이 아니거나 60초를 넘으면 400 `bad_file`, 200 MB를 넘으면 413 `too_large`. 휴대폰의 "60초" 동영상은 몇 프레임 더 긴
  일이 많아서 화면은 61초부터 막는다. 서버도 같은 여유를 둔다.
- **대기열:** 한 개에 5~15분이라 사진과 따로 세고, 기다리는 것은 2개까지(넘으면 503 `queue_full`)를 제안한다.

## 5. 작업 상태

`GET /api/v1/jobs/{job_id}` — 프런트는 1초마다 묻고, `done`이나 `failed`가 오면 멈춘다.

| `status` | 뜻 | 함께 오는 값 |
|---|---|---|
| `queued` | 대기 중 | `queue_position` (1이면 다음 차례), `estimate_s` (어림 대기 시간) |
| `running` | 처리 중 | `stage`, `elapsed_s` |
| `done` | 완료 | `result` (아래) |
| `failed` | 실패 | `error` (2번의 모양) |

사진의 `stage`는 `find_object`(배경 지우기) → `generate`(3D 만들기) → `fit_camera`(카메라 맞추기) → `saving`
순서다.

동영상의 `stage`(12/22 프런트 제안)도 넷이다. 시간은 RTX 5060 Ti에서 71초짜리 동영상(235장)으로 잰 값이다.

| `stage` | 화면 이름 | 하는 일 | 잰 시간 |
|---|---|---|---|
| `extract_frames` | 프레임 뽑기 | 동영상에서 초당 약 10장, 240장까지 | 카메라 찾기에 포함 |
| `find_cameras` | 카메라 위치 찾기 | LoopMap으로 장면마다 카메라 위치와 방향 | 2분 19초 |
| `train` | 3D 학습 | 3DGS 학습 | 7,000스텝 2분 18초, 30,000스텝 13분 2초 |
| `saving` | 저장 | 약속한 좌표로 돌리고 줄여서 `.sog`로 | 약 10초 |

`elapsed_s`는 사진처럼 처리를 시작한 뒤의 초다. 화면은 60초가 넘으면 "3분 07초"로 바꿔 보인다.

```json
{ "job_id": "p_20261216_140312_a1b2", "kind": "photo", "status": "running", "stage": "generate", "elapsed_s": 4.2 }
```

```json
{
  "job_id": "p_20261216_140312_a1b2", "kind": "photo", "status": "done",
  "result": {
    "model": { "url": "/media/jobs/p_20261216_140312_a1b2/model.ply", "format": "ply",
               "bytes": 8912896, "gaussians": 131072 },
    "camera": { "url": "/media/jobs/p_20261216_140312_a1b2/camera.json", "reliable": true },
    "mesh": { "faces": 20000,
              "glb": { "url": "/media/jobs/p_20261216_140312_a1b2/model.glb", "bytes": 48000, "draco": true },
              "stl": { "url": "/media/jobs/p_20261216_140312_a1b2/model.stl", "bytes": 1000084,
                       "size_mm": [58.2, 56.0, 100.0] } },
    "input_url": "/media/jobs/p_20261216_140312_a1b2/input.png",
    "thumbnail_url": "/media/jobs/p_20261216_140312_a1b2/thumb.jpg",
    "mode": "fast", "config": "distill2_k10_g131072",
    "seconds": 12.4, "wait_s": 18.0
  }
}
```

동영상이 끝나면(12/22 프런트 제안):

```json
{
  "job_id": "v_20261222_151617_a6e4", "kind": "video", "status": "done",
  "result": {
    "model": { "url": "/media/jobs/v_20261222_151617_a6e4/model.sog", "format": "sog",
               "bytes": 3997374, "gaussians": 300000 },
    "camera": null, "mesh": null, "input_url": null,
    "thumbnail_url": "/media/jobs/v_20261222_151617_a6e4/thumb.jpg",
    "frames": 235, "seconds": 921.0, "wait_s": 0.0
  }
}
```

```json
{ "job_id": "p_20261216_140312_a1b2", "kind": "photo", "status": "failed",
  "error": { "code": "no_object", "message": "사진에서 물체를 찾지 못했습니다. 물체 하나가 크게 나온 사진을 넣어 주세요." } }
```

## 6. 결과 파일

- **3D (`model`)**: 지금은 표준 3DGS `.ply`다. 가우시안 131,072개면 8.5 MiB다. 3D 뷰어 라이브러리를 고른 뒤(지시 10의
  2번) 더 작은 압축 형식(`.spz`, `.sog` 등)을 쓰게 되면 `format` 값만 늘린다. `.ply`는 그대로 남긴다.
- **카메라 (`camera`)**: 사진을 찍은 카메라의 위치와 방향이다. 형식은 `idol-lite camera v1`이고 설명은
  [idol-lite.md](idol-lite.md)에 있다. 뷰어는 `ply.c2w`의 위치에서 방위각과 고도를 계산해 사진과 같은 방향에서 보여
  주기 시작할 수 있다([scripts/lite_app.py](../scripts/lite_app.py)의 `make`가 그렇게 한다). `reliable`이
  `false`면 카메라가 사진과 잘 맞지 않은 것이니, 첫 화면을 정면으로 둔다. 동영상 결과는 `camera`가 `null`이다.
- **동영상의 3D (`model.format`이 `sog`, 12/22 프런트 제안)**: 물체 하나가 아니라 장소 전체라서, 화면은 돌려 보기만 하고
  내려받기와 비슷한 물체를 보이지 않는다. `mesh`는 `null`이다. `frames`(쓴 장면 수)와 `seconds`(프레임 뽑기부터 저장까지)를
  화면이 "만든 정보"로 보인다.
  - **크기:** 30 MB까지. 기본은 가우시안 30만 개, 구면 조화 1차로 4.0 MB다(50만 개·2차는 7.0 MB). SOG 버전은 2로 쓴다. 지금
    뷰어(Spark 2.4.0)로 확인한 버전이다.
  - **좌표:** 파일만으로 첫 화면이 맞도록 저장할 때 좌표를 맞춘다. 원점은 카메라들이 바라본 점, 위쪽은 -y(사진의 `.ply`와
    같다), 첫 카메라는 +z 쪽, 카메라까지의 평균 거리는 1이다. 화면은 거리 1.1, 위로 10도에서 시작한다. 계산은
    [`frontend/mock/prepare_video.py`](../frontend/mock/prepare_video.py)의 `scene_frame`에 있다.
  - **라이선스:** 카메라 위치를 찾는 LoopMap은 비상업 연구용(FAIR Noncommercial Research License)이고 결과물에도 조건이
    이어진다. 결과를 밖에 줄 때는 `MODEL_USAGE_NOTICE.txt`와 라이선스 문서를 함께 둔다. 화면도 한 줄로 알린다.
- **메시 (`mesh`, 12/12 추가)**: "3D 파일 내려받기"용 파일 두 개다. 화면에 보여 주는 것은 위의 `model`(가우시안)이고,
  메시는 가우시안을 열지 못하는 곳에서 쓰는 용도다. 가우시안을 메시로 바꾼 뒤 2만 면으로 줄인 같은 메시를 두 형식으로
  준다(README "가우시안 → 메시 → 가벼운 GLB 시험", Open3D·MIT).
  - `glb`: 색이 있는 3D 파일. 블렌더, 게임 엔진, 휴대폰 AR 보기 등에서 연다. Draco로 줄여 47~71 KB다.
  - `stl`: 3D 프린터용. 모양만 있고 색은 없다. 단위는 mm이고, 가장 긴 변을 100 mm로 맞춰 바닥(z = 0)에 세워 둔다.
    `size_mm`은 가로·세로·높이다. 압축이 없어 2만 면이면 1.0 MB다.
  - 둘 중 만들지 못한 것은 `null`이고, 둘 다 없으면 `mesh`가 `null`이다. 내려받기 링크가 다른 주소에서 열려도 파일로
    저장되게 `Content-Disposition: attachment`를 붙인다.
  - 작업마다 늘 만들지, 누를 때 만들지는 정할 것이다(TSDF 0.5초 + 면 줄이기 0.1~1.6초는 잰 값, Draco 인코딩은 지금
    Node.js 도구로 한다).
- **입력 (`input_url`)**: 모델이 실제로 본 1024×1024 이미지다(배경을 지우고 물체 둘레로 자른 것).
- 사용자 사진과 결과는 공개 저장소에 올리지 않는다. 보관 기간과 지우는 방법은 정할 것.

## 7. 비슷한 물체 추천

`GET /api/v1/jobs/{job_id}/similar?limit=5`

```json
{
  "job_id": "p_20261216_140312_a1b2",
  "items": [
    { "id": "demo:nb-armchair", "name": "안락의자", "source": "demo",
      "thumbnail_url": "/media/catalog/demo/nb-armchair.jpg",
      "model_url": "/media/catalog/demo/nb-armchair.ply",
      "camera_url": "/media/catalog/demo/nb-armchair_camera.json", "similarity": 0.83 }
  ]
}
```

- `similarity`는 코사인 유사도다(−1~1, 클수록 비슷). 큰 것부터 준다.
- `camera_url`(12/12 추가)은 그 물체를 사진 방향에서 보여 주기 시작할 카메라다. 없으면 `null`이고, 뷰어는 정면에서 시작한다.
- `source`는 `demo`(Idol 데모 예제 94장, Apache-2.0), `co3d`(비상업 라이선스라 공개 저장소에 올리지 않음),
  `user`(다른 사용자가 만든 결과)다. `user`를 넣을지와 그 범위는 정할 것.
- 작업이 `done`이 아니면 `409`와 `{"error": {"code": "not_ready", ...}}`를 준다.
- 동영상 작업은 추천하지 않는다(12/22 프런트 제안): 물체 하나가 아니라 장소라서다. `items`가 빈 목록이고, 화면은 묻지 않는다.

## 8. 특징 벡터를 넘기는 형식 (모델 → 백엔드)

생성할 때 `<name>_embedding.json`이 같이 나온다(`src/idol_compress/embedding.py`). 3D를 만들려고 계산한 DINOv3 출력에서
떼어 내므로 신경망을 더 돌리지 않는다.

```json
{
 "format": "idol-lite embedding v1",
 "model": "facebook/dinov3-vith16plus-pretrain-lvd1689m",
 "output": "class token of the layer-normalised last hidden state",
 "kind": "cls",
 "input": "the image Idol encodes: object cropped, background removed, 1024 x 1024 (<name>_input.png)",
 "mode": "real",
 "dim": 1280, "dtype": "float32", "byte_order": "little", "normalized": true,
 "vector_b64": "(float32 1280개 = 5,120바이트를 base64로, 6,828자)"
}
```

- **어느 출력인가:** Idol은 물체를 잘라 배경을 지운 1024×1024 사진을 DINOv3 ViT-H+/16에 넣고, 마지막 층 출력에 layer norm을
  한 번 더 건다. 그 결과는 토큰 4,101개(클래스 토큰 1, 레지스터 4, 16×16 조각마다 1 = 4,096)이고 토큰마다 1,280개 값이다.
  이 중 클래스 토큰(사진 전체를 요약하도록 학습된 토큰)을 길이 1로 맞춰 쓴다.
- `normalized: true`라서 백엔드는 내적만으로 코사인 유사도를 얻는다.
- `mode`는 사진을 자른 방식이다(`real`: 물체의 1.7배, `synthetic`: 1.2배). 자르는 폭이 다르면 벡터도 조금 달라지므로 DB와
  질문 사진을 같은 방식으로 만든다. 데모 DB는 `real`로 만들었다.
- `model`, `kind`, `mode` 중 하나라도 다른 벡터끼리는 비교하지 않는다.
- 데모 예제 DB는 `python scripts/similar.py build --images third_party/idol-sdk/demo/examples --db <파일.npz>`로 만든다.
  DINOv3 가중치는 쓰는 사람이 Meta에서 직접 받으므로, DB도 각자 만들고 공개 저장소에 올리지 않는다.
- 저장과 검색은 백엔드 담당이 맡는다. 94개쯤은 numpy 내적 한 번이면 충분하고, 수만 개를 넘으면 pgvector나 FAISS 같은
  벡터 검색을 쓴다.

## 9. 사진 처리 쪽에서 백엔드가 알아야 할 것

**한 스레드 규칙.** 모델을 올리고, 예열하고, 3D를 만드는 일을 모두 한 스레드(또는 한 프로세스)에서 해야 한다.
빠르게 하려고 DiT를 컴파일해 두는데, 컴파일된 DiT는 컴파일한 스레드에서만 제대로 돈다. 그래서 Django 요청을 받는
스레드에서 바로 부르지 말고, GPU 작업자 프로세스 하나가 대기열에서 작업을 하나씩 꺼내 처리한다. 참고 구현은
[scripts/lite_app.py](../scripts/lite_app.py)의 `App.run`이다. 웹 요청은 다른 스레드에서 받고, GPU 일은 모두
주 스레드가 차례로 한다.

**한 번에 한 장.** GPU 하나에 작업자 하나를 둔다. 동시에 들어온 사진은 기다린다. 빠른 모드가 한 장에 약 12초(어림)라면
10명이 동시에 올릴 때 10번째 사람은 약 2분 기다린다.

**서버를 켜는 데 걸리는 시간.** 모델 올리기 약 70초, 첫 사진(컴파일) 약 45초다. 설치 뒤 맨 처음이나 컴파일 캐시가
없으면 몇 분 걸리므로 넉넉히 5분으로 잡는다. 예열이 끝날 때까지는 `GET /api/v1/health`가
`{"photo_worker": "warming_up"}`을, 끝나면 `"ready"`를 준다. 사진 올리기는 `warming_up` 동안 503을 준다
(또는 대기열에 넣고 기다리게 한다: 정할 것).

**모드 두 개 (제안값, 확정은 두 담당자가 한다).**

| 모드 | 설정 파일 | 생성 시간 (잰 값) | 카메라 맞추기 | 한 장 합계 (어림) | VRAM 최대 | 근거 |
|---|---|---|---|---|---|---|
| `fast` | `configs/distill2_k10_g131072.yaml` (10스텝 학생) | 8.1초 | 3~4초 (최대 7초) | 약 12~13초 | 5.19 GiB | 블라인드 비교에서 int8 + 10스텝과 구별되지 않고 1~2점이 없었다 |
| `quality` | `configs/int8_steps20_g131072.yaml` (int8 + 20스텝) | 23.4초 | 3~4초 (최대 7초) | 약 27~28초 | 4.71 GiB | 블라인드 비교에서 가장 높았지만 원본 대비 2.8배라 목표(5배)에 못 미친다 |

- 생성 시간은 평가 사진 40장의 중앙값이다(RTX 5060 Ti, 배경 지우기 포함, 가우시안 262,144개로 잰 값). 가우시안 수는
  시간을 거의 바꾸지 않는다. 경량 Idol 모듈로 돌리면 파일 쓰기 등으로 1초쯤 더 걸렸다(int8 + 10스텝: 11.7초 → 약 13초).
- 131,072개 설정 둘은 가우시안 수만 줄인 것이다. `int8_steps20_g131072.yaml`은 이번에 만들었고 아직 재지 않았다.
- 같은 품질로 더 빠른 판도 있다. `configs/distill2_k10_int8.yaml`(10스텝 학생 + int8)은 7.0초, VRAM 4.71 GiB이고
  LPIPS 차이가 0.0003이다.
- **두 모드를 한 작업자에 같이 올리면 메모리가 얼마나 드는지는 아직 재지 않았다.** 설정마다 DiT를 따로 올리므로 하나만
  올릴 때보다 더 든다. 이 PC는 RAM이 16 GB라 큰 모델 둘을 동시에 올리다 멈출 수 있다. 12/16 첫 연결은 `fast` 하나로
  시작하고, 두 모드는 따로 재 보고 정하자는 것이 제안이다.

**카메라 맞추기 켜기/끄기.** 모델이 예측한 카메라는 사진과 맞지 않는다(물체가 0.67배쯤 작게 나오고, 방향도 틀릴 때가
있다). 켜 두면 3D를 사진에 다시 맞춰서 3~4초(최대 7초) 더 걸린다. 끄면 3D 자체는 같고 `camera.json`만 예측값
그대로다. 뷰어의 첫 시점이나 동영상 복원과 겹쳐 보기처럼 카메라를 쓰는 곳이 있으면 켠다. 켜려면 gsplat이 설치돼 있어야
한다(빌드 10~20분, Visual Studio 2022 C++ 빌드 도구 필요, [idol-lite.md](idol-lite.md)).

**DINOv3는 각자 받는다.** 경량 Idol은 사진을 읽을 때 DINOv3를 쓴다. 라이선스상 파일을 넘겨줄 수 없으므로, 작업자를
돌릴 PC의 주인이 직접 Meta에 신청해 받아야 한다(방법은 [idol-lite.md](idol-lite.md)의 1번). 승인을 기다려야 할 수
있으니 먼저 신청한다.

**실패하는 경우.** 사진에서 물체를 찾지 못하면 `ValueError`가 나고 메시지에 `object`가 들어 있다. 이것은 `no_object`로,
나머지 예외는 `failed`로 돌려준다. 어떤 사진이 와도 작업자는 죽지 않고 다음 작업으로 넘어가야 한다.

**만드는 파일.** `IdolLite.generate`는 `<이름>.ply`, `<이름>_camera.json`, `<이름>_input.png`, `<이름>_run.json`,
`<이름>_embedding.json`(8절)을 쓴다. `_run.json`에 단계별 시간과 메모리가 있다.

## 10. 프런트를 어디서 띄울지 (정할 것)

- **Django가 프런트 파일도 같이 준다:** 주소의 출처가 같아서 CORS 설정이 필요 없다.
- **따로 띄운다** (예: 개발 중 Vite `http://localhost:5173`): 백엔드가 CORS를 허용해야 한다.
  - `Access-Control-Allow-Origin`에는 프런트 주소만 적는다(`*`는 쓰지 않는다). Django라면 `django-cors-headers`의
    `CORS_ALLOWED_ORIGINS`다.
  - 휴대폰 시험은 같은 와이파이에서 PC의 IP 주소로 들어오므로 그 주소(예: `http://192.168.0.10:5173`)도 넣는다.
  - 허용 메서드는 `GET`, `POST`, 헤더는 `Content-Type`이면 된다. 로그인이 없으므로 쿠키는 쓰지 않는다.
  - `.ply` 같은 결과 파일 주소에도 같은 CORS가 적용돼야 한다. 뷰어가 파일을 `fetch`로 받기 때문이다.

## 11. 정할 것

1. 모드 이름과 기본값 (제안: `fast` = 10스텝 학생, `quality` = int8 + 20스텝, 가우시안 131,072개)과, 두 모드를
   한 작업자에 둘지
2. 동영상: 4·5·6·7절의 12/22 제안(상한, `stage` 이름, `.sog` 결과와 좌표, 추천 없음)을 백엔드가 확정한다. 학습 스텝 수도 정하면
   화면의 "보통 5~15분"을 좁힌다(`ProgressScreen.js`의 `TYPICAL_VIDEO`)
3. 대기열 상한, 예열 중 사진을 받아 둘지
4. 추천: 다른 사용자 결과(`user`)를 넣을지, 몇 개를 줄지. 가장 높은 점수가 낮을 때(데모 그림으로 보면
   0.2 아래) "비슷한 물체 없음"으로 보일지, 0.98을 넘는 거의 같은 그림을 뺄지(README "비슷한 물체 추천 v1")
5. 상태를 묻는 방식: 처음에는 1초 폴링, 필요하면 나중에 SSE나 WebSocket
6. 결과 보관 기간과 지우는 방법
7. 프런트를 Django가 같이 줄지, 따로 띄울지
8. 로그인: 시연용으로 같은 와이파이 안에서만 쓰고 인터넷에 열지 않는다는 전제로 지금은 없다
9. 필드 값이 틀릴 때(`mode` 등)의 응답. 가짜 서버는 400 `bad_request`로 답한다. 동영상을 아직 받지 않을 때는
   501 `not_implemented`로 답한다
10. 내려받을 메시(`mesh`: GLB, STL)를 작업마다 늘 만들지, 내려받기를 누를 때 만들지. STL의 기본 크기(지금 가장 긴 변 100 mm)

가짜 서버 [frontend/mock](../frontend/mock/README.md)는 이 문서대로 답한다. `frontend/mock/check.py --base <주소> --real`로
진짜 백엔드가 같은 약속을 지키는지 점검할 수 있다.
