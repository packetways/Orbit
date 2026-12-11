# 경량 Idol v1 사용법

사진 한 장을 넣으면 3D 가우시안(`.ply`)과 그 사진을 찍은 카메라가 나온다. 원본 Idol에 INT8 양자화와 10스텝을 적용한
설정(`configs/int8_steps10.yaml`)이고, 새로 학습한 가중치는 쓰지 않는다. 학습한 5스텝 모델은 2번의 "빠른 모드"다.

## 0. 팀원이 할 일 (순서대로)

- [ ] **1. Meta에 DINOv3를 신청한다.** 승인을 기다려야 할 수 있으니 가장 먼저 한다. 방법은 1번의 "DINOv3는 각자 Meta에 신청해야 한다".
- [ ] **2. 저장소를 받아 설치한다.** [README.md](../README.md)의 "빠른 시작"에서 `requirements.txt` 줄까지. 이미 받아 둔 사람은 `git pull` 뒤에
  `requirements.txt` 줄만 다시 실행한다.
- [ ] **3. gsplat을 설치한다.** 먼저 Visual Studio 2022의 "C++를 사용한 데스크톱 개발"(빌드 도구)을 설치하고 `scripts\build_gsplat.py`를 실행한다(10~20분).
- [ ] **4. 받은 DINOv3를 변환하고 검사한다.** `scripts\convert_dinov3.py`, 그다음 `scripts\check_env.py`가 모두 OK인지 본다.
- [ ] **5. `try_idol.bat`을 더블클릭해 실행을 확인한다.** 예제 의자가 3D로 보이면 된 것이다. 그다음 아무 사진이나 하나 넣어 본다.
- [ ] **6. CO3D 물체 3~5개를 보낸다.** 물체마다 다음이 필요하다.
  - 사진(`images/`)과 마스크(`masks/`)
  - `frame_annotations.jgz` (카메라가 들어 있다)
  - **복원한 물체의 중심 위치** (CO3D 좌표). 사진 한 장으로는 물체까지의 거리를 알 수 없어서 필요하다([co3d-cameras.md](co3d-cameras.md)).

CO3D는 CC BY-NC 4.0(비상업)이다. **이 공개 저장소에 올리지 말고** 따로 보낸다([licenses.md](licenses.md)).

| 단계 | 개발 PC (Windows 10, RTX 5060 Ti) | 새 PC에서 처음부터 |
|---|---|---|
| 2. 저장소 받기와 패키지 설치 | 됨 | **아직 시험 안 함** |
| 3. gsplat 빌드 | 됨 | **아직 시험 안 함** |
| 4. DINOv3 변환과 검사 | 됨 | **아직 시험 안 함** |
| 5. `try_idol.bat` | 같은 페이지를 명령으로 켜서 사진 한 장을 만들어 봄. 더블클릭으로 켜는 것은 **아직 시험 안 함** | **아직 시험 안 함** |
| 6. 실제 CO3D 사진으로 생성하고 겹치기 | **아직 시험 안 함** (가짜 CO3D 카메라로만 검사) | |

막히면 오류 메시지를 그대로 보낸다. 알려진 문제는 [setup-windows.md](setup-windows.md)에 있다.

## 1. 준비

필요한 것: NVIDIA GPU(VRAM 8 GB 이상 권장), Python 3.12, 디스크 약 10 GB. 설치 명령은 [README.md](../README.md)의
"빠른 시작"과 같다. **gsplat도 설치한다**(`scripts/build_gsplat.py`, 10~20분, Visual Studio 2022 C++ 빌드 도구 필요). 카메라를
사진에 맞추는 데 쓴다(5번). `.ply`만 필요하면 설치하지 않고 `--no-fit-camera`로 실행해도 된다.

| 체크포인트 | 받는 방법 | 크기 |
|---|---|---|
| Idol (`speridlabs/idol`) | 처음 실행할 때 자동 | 2.9 GB |
| FLUX.2 VAE (`black-forest-labs/FLUX.2-klein-4B`의 `vae/`) | 처음 실행할 때 자동 | 0.2 GB |
| **DINOv3 ViT-H+/16** | **각자 Meta에 신청** (아래) | 3.1 GB |

### DINOv3는 각자 Meta에 신청해야 한다

DINOv3는 Idol이 사진을 읽을 때 쓰는 모델이다. 없으면 경량 Idol이 돌지 않는다. 라이선스에 동의한 사람이 직접 받는
방식이라 이 저장소에는 들어 있지 않다.

1. https://ai.meta.com/resources/models-and-libraries/dinov3-downloads/ 를 연다.
2. 이름, 생년월일, 이메일, 국가, 소속을 적고 DINOv3 License에 동의한다. 이름과 소속은 **줄임말이나 특수문자 없이
   정식 이름**으로 적는다. 어기면 승인이 안 될 수 있다고 양식에 적혀 있다.
3. 승인되면 메일로 다운로드 링크가 온다. **링크는 며칠 뒤 만료되므로 바로 받는다.** 목록에서 **ViT-H+/16** 하나만 받으면
   된다. 파일 이름은 `dinov3_vith16plus_pretrain_lvd1689m-7c1da9a5.pth`다.
4. 받은 파일을 변환한다. 파일이 온전한지와 변환이 맞는지까지 검사한다(약 3분).

   ```powershell
   git clone https://github.com/facebookresearch/dinov3 .cache\src\dinov3
   ```
   ```powershell
   .\.venv\Scripts\python.exe scripts\convert_dinov3.py <받은 .pth 파일 경로>
   ```

## 2. 실행

**브라우저에서 해 보기**: 저장소 폴더의 `try_idol.bat`을 더블클릭한다(`scripts/lite_app.py`). 사진을 끌어다 놓거나 Ctrl+V로 붙여 넣으면
3D가 되고, 마우스로 돌려 보고 `.ply`를 받을 수 있다. 모델을 올리는 데 2~4분 걸리고 그다음은 사진 한 장에 15~20초다. 이 PC에서만
열리는 페이지(`http://localhost:8791`)이고 사진을 밖으로 보내지 않는다. 결과는 `results/outputs/app`에 쌓인다. 검은 창을 닫으면 꺼지고
GPU 메모리(약 7 GB)도 돌려준다. 5스텝 학생으로 켜려면 `try_idol.bat --config configs\distill2_k5.yaml`이다.

명령줄:

```powershell
.\.venv\Scripts\python.exe scripts\idol_lite.py --image 사진.jpg --out out
```

폴더를 통째로 넣을 수 있다. 마스크는 확장자를 뺀 파일 이름으로 짝을 맞춘다(CO3D의 `images/`, `masks/` 구조 그대로).

```powershell
.\.venv\Scripts\python.exe scripts\idol_lite.py --image images --mask masks --out out
```

파이썬:

```python
from idol_compress.lite import IdolLite

idol = IdolLite()                       # 모델을 올린다. 한 번만 만들고 계속 쓴다
result = idol.generate("images/frame000001.jpg", "out", mask="masks/frame000001.png")
print(result.ply_path, result.seconds, result.peak_vram_gib)
print(result.camera_reliable)           # False면 카메라를 믿지 않는다 (5번)
idol.close()                            # GPU 메모리 반납
```

| 인자 | 기본값 | 뜻 |
|---|---|---|
| `mask` | 없음 | 물체 마스크. 사진과 크기가 같아야 하고, 값이 절반 이상인 픽셀을 물체로 본다. 없으면 배경을 자동으로 지운다 |
| `mode` | `real` | `real`: 사진(물체 둘레 여백 1.7배), `synthetic`: 렌더·생성 이미지(1.2배) |
| `seed` | 42 | 같은 값이면 같은 결과. 안 보이는 뒷면이 마음에 안 들면 바꿔 본다 |
| `name` | 사진 이름 | 결과 파일 이름의 앞부분 |
| `drop_loose` | 꺼짐 | 배경을 자동으로 지운 뒤 물체와 떨어진 작은 조각도 지운다(가장 큰 조각 넓이의 5% 미만). 어수선한 곳에서 찍은 사진에 켠다. 명령줄에서는 `--drop-loose`. 물체의 작은 부품이 떨어져 보이면 그것도 지워질 수 있다 |
| `fit_camera` | 켜짐 | 예측된 카메라를 사진에 맞춘다(3~4초). 끄면(`--no-fit-camera`) 모델이 예측한 그대로 저장한다 |

### 빠른 모드: 5스텝 학생

생성이 약 12초에서 5초로 줄어든다. 대신 물체를 원본과 다른 방향으로 놓을 때가 있다(40장 중 4장, [README.md](../README.md)의 그림).
학습한 가중치를 한 번 받고 `--config`만 바꾼다. 파이썬에서는 `IdolLite("configs/distill2_k5.yaml")`이다.

```powershell
.\.venv\Scripts\hf.exe download yoon57296/idol-fewstep k5/student.safetensors --local-dir .cache\distill\runs2
.\.venv\Scripts\python.exe scripts\idol_lite.py --image 사진.jpg --out out --config configs\distill2_k5.yaml
```

## 3. 결과 파일

| 파일 | 내용 |
|---|---|
| `<이름>.ply` | 3D 가우시안 262,144개. 표준 3DGS 형식이라 SuperSplat 같은 뷰어에서 바로 열린다(약 17 MB) |
| `<이름>_camera.json` | 입력 사진을 찍은 카메라. 사진에 맞춘 값이고, 모델이 예측한 원래 값은 `idol`에 있다 |
| `<이름>_input.png` | 모델이 실제로 본 1024×1024 사진(배경을 지우고 물체 중심으로 자른 것) |
| `<이름>_run.json` | 설정, 단계별 시간, VRAM |
| `<이름>_embedding.json` | 비슷한 물체 찾기용 특징 벡터(DINOv3 클래스 토큰, 1,280개 값). 형식은 [api.md](api.md) 8절. 끄려면 `--no-embedding` |

## 4. 좌표 기준 — `.ply`와 카메라를 같이 쓸 때

**`.ply`에는 `camera.json`의 `ply.w2c`를 쓴다. 맨 바깥의 `w2c`는 `.ply`와 기준이 다르다.**

`w2c`, `ply.w2c`, `intrinsics`는 사진에 맞춘 카메라다. 쓰기 전에 **`fit.reliable`이 `true`인지 확인한다**(5번).

| | 위쪽 | 기준 | 쓰는 행렬 |
|---|---|---|---|
| `.ply`에 저장된 좌표 | **−y** (y가 아래) | 파일에 적힌 값 그대로 | `ply.w2c`, `ply.c2w` |
| Idol 물체 좌표 | **+z** | Idol 모델 안에서 쓰는 좌표 | `w2c`, `c2w` |

- **축이 바뀌는가**: 바뀐다. 원본 Idol이 `.ply`를 저장할 때 x축으로 90도 돌린다.
  `(x, y, z)_ply = (x, −z, y)_idol`. 돌리기만 하고 **좌우가 뒤집히지는 않는다**(행렬식 +1).
- **카메라 축**: 네 행렬 모두 **OpenCV 규약**이다. x 오른쪽, y 아래, z 앞(카메라가 보는 쪽). 열벡터에 곱한다:
  `p_camera = w2c @ [x, y, z, 1]`. OpenGL·Blender(y 위, z 뒤)나 PyTorch3D·CO3D(x 왼쪽, y 위)와는 다르므로 그쪽 도구에
  넣을 때는 축을 바꿔야 한다. CO3D 카메라를 이 규약으로 바꾸는 방법은 [co3d-cameras.md](co3d-cameras.md)에 있다.
- **원점과 크기**: 물체 중심이 원점이고 물체는 `[-0.5, 0.5]` 정육면체 안에 들어간다. 미터가 아니다. **정육면체를 꽉 채우지는
  않는다**(`real`에서 긴 변 0.76 ~ 0.99). 물체 크기를 1로 가정하지 말고 파일에서 잰다. 실제 물체나 다른 복원 결과와 합치려면
  크기를 따로 맞춰야 한다.
- **내부 파라미터**: `intrinsics`는 원본 사진이 아니라 **잘라 낸 1024×1024 사진(`_input.png`) 기준**이다. `cx`, `cy`는 정확히
  512가 아니다. 잘라 낸 사각형의 가운데와 물체 중심이 조금 다르기 때문이니, 512로 바꿔 쓰지 않는다.
- **원본 사진으로 되돌리기**: `crop.box = [x0, y0, x1, y1]`이 원본 사진에서 잘라 낸 사각형이다(픽셀, 사진 밖으로 나갈 수
  있음). 원본 사진 기준 내부 파라미터는 다음과 같다.

  ```python
  s = (x1 - x0) / 1024
  fx_photo, cx_photo, cy_photo = fx * s, x0 + cx * s, y0 + cy * s
  ```
- 휴대폰 사진처럼 회전 정보(EXIF)가 있으면 똑바로 세운 뒤 처리한다. `crop.source_size`도 세운 뒤의 크기다.

`.ply`를 저장된 카메라로 렌더하는 예(gsplat):

```python
import json, numpy as np
cam = json.load(open("out/frame000001_camera.json", encoding="utf-8"))
w2c = np.array(cam["ply"]["w2c"])                     # .ply 좌표 -> 카메라 (OpenCV)
k = cam["intrinsics"]
K = np.array([[k["fx"], 0, k["cx"]], [0, k["fy"], k["cy"]], [0, 0, 1]])
# gsplat.rasterization(means, quats, scales, opacities, colors, viewmats=w2c[None], Ks=K[None], width=1024, height=1024)
```

## 5. 카메라 맞추기와 겹침 검사

Idol이 예측한 카메라는 그대로 쓸 수 없다. 그래서 생성이 끝나면 카메라를 물체 둘레로 옮기며 렌더해, 사진과 색·윤곽이 가장 잘
겹치는 자리를 찾는다(`src/idol_compress/camera_fit.py`). 3D 물체는 바꾸지 않는다.

**왜 틀리나**

- **크기: 원본 Idol도 틀린다.** 모델이 예측하는 화면 폭(`radius × tan(fov / 2)`, 물체 크기 1 기준)은 사진을 얼마나 넓게
  잘랐는지와 거의 상관없이 1 근처다. 원본 50스텝에서 여백을 1.2배에서 1.7배로 넓히면 맞는 폭은 1.32배가 되는데 예측은
  1.04배만 커졌다. 그래서 상수 하나를 곱해서는 고칠 수 없다. 이유는 아래 "크기가 틀리는 원인".
- **방향: 10스텝으로 줄인 탓에 틀린다.** 예측 방향이 정면(yaw 90도) 쪽으로 쏠린다. 25스텝과 50스텝은 오차 중앙값이 4도다.

**맞춘 결과** (2026-12-10, idol-sdk 예제 이미지 16장. 물체 모양이 사진과 맞는 것만 평균)

| | 사진 수 | 마스크 IoU | 위치 차이 | 좌우 방향 오차(중앙값 / 최대) | 크기 |
|---|---|---|---|---|---|
| 여백 1.7 (`real`), 예측 그대로 | 14 | 0.56 | 1.6% | 19도 / 34도 | 0.77배 |
| 여백 1.7 (`real`), **맞춘 뒤** | 14 | **0.96** | 0.2% | 0도 / 4도 | 0.99배 |
| 여백 1.2 (`synthetic`), 예측 그대로 | 15 | 0.35 | 2.1% | 19도 / 30도 | 0.60배 |
| 여백 1.2 (`synthetic`), **맞춘 뒤** | 15 | **0.97** | 0.3% | 0도 / 4도 | 0.99배 |
| 원본 50스텝, 여백 1.2, 예측 그대로 | 15 | 0.40 | | 4도 / 11도 | 0.64배 |

그림은 [results/grids/lite_overlay.png](../results/grids/lite_overlay.png)에 있다. 왼쪽부터 사진, 예측 그대로 렌더, 겹친 것, 맞춘 뒤
렌더, 겹친 것이다. 초록은 사진에만, 빨강은 렌더에만 있는 부분이고 노랑은 겹친 부분이다.

위 표는 맞출 때와 비슷한 기준으로 채점한 것이라, 정답 카메라를 아는 시험을 따로 했다(`scripts/check_camera_fit.py`, 각 40번).

| | 방향 오차(중앙값) | 5도 안 | 크기 오차(중앙값 / 최대) |
|---|---|---|---|
| 사진 속 물체와 3D가 같을 때 | 0.2도 | 40 / 40 | 0.5% / 1.6% |
| 3D가 조금 다를 때(50스텝 물체를 찍고 10스텝 물체로 맞춤) | 1.1도 | 37 / 40 | 0.6% / 12.3% |

**언제 믿으면 안 되나**

- `fit.reliable`이 `false`일 때(맞춘 뒤에도 IoU 0.85 미만). 만들어진 물체의 모양이 사진과 다르거나, 의자 다리처럼
  가는 부분이 많아 조금만 어긋나도 IoU가 떨어지는 경우다. 16장 중 여백 1.7에서 2장, 1.2에서 1장이 그랬다. 이때는 아래 검사의
  겹친 그림을 눈으로 본다(여백 1.7의 스툴은 그림에서는 잘 겹쳤다).
- 도넛이나 컵처럼 **빙 둘러 비슷한 물체의 좌우 방향**. 윤곽이 같아서 `reliable`이 `true`여도 방향이 틀릴 수 있다. 위 시험에서
  도넛 하나가 38도 틀렸다.
- 실제 사진(CO3D)으로는 아직 재지 않았다. 위 이미지는 모두 렌더이거나 생성된 이미지다.

**크기가 틀리는 원인** (2026-12-10, 원본 가중치 25스텝, 8장, [camera_margin.csv](../results/csv/camera_margin.csv))

모델은 사진의 화면 폭이 늘 비슷하다고 보고, 사진 속 물체가 작으면 **카메라가 아니라 물체를 작게** 만든다.

| 사진을 자른 여백 | 예측한 화면 반폭 | 사진에 맞는 반폭 | 렌더된 크기(맞는 값 = 1) | 만들어진 물체의 긴 변 |
|---|---|---|---|---|
| 1.2 (`synthetic`) | 0.95 | 0.60 | 0.64배 | 0.98 |
| 1.7 (`real`) | 0.99 | 0.74 | 0.75배 | 0.87 |
| 2.2 | 1.00 | 0.86 | 0.88배 | 0.78 |
| 3.0 | 0.92 | 0.93 | **1.01배** | 0.66 |

바짝 자른 사진에 폭 1인 카메라가 맞으려면 물체가 1보다 커야 하는데, 물체는 한 변 1인 정육면체를 넘을 수 없다. 그래서 크기가 한계에
막히고 작게 렌더된다. 여백이 넓어 한계에 닿지 않으면 평균은 맞는다(물체마다 0.81 ~ 1.19배로 흔들린다).

| 원인 후보 | 확인한 방법 | 판단 |
|---|---|---|
| 학습 사진의 화면 폭이 거의 일정했다 | 위처럼 여백을 바꿔 봄 | **가장 유력.** 학습 코드와 데이터가 SDK에 없어 직접 확인하지는 못했다 |
| 가이던스(CFG 3.0)가 카메라 값을 밀어낸다 | 가이던스를 끄고 같은 실험 | 주원인이 아니다. 여백 1.2에서 0.64배가 0.68배로 바뀔 뿐이다 |
| 시작 노이즈에 따라 흔들린다 | 같은 사진을 시드 3개로 생성 | 원인이 아니다. 예측 폭의 표준편차가 0.04다 |

여백을 3.0으로 바꾸면 예측 크기는 평균적으로 맞지만 권하지 않는다. 물체마다 여전히 최대 19% 틀리고, 사진 속 물체가 작아져 모델이 보는
픽셀이 줄어든다. 카메라 맞추기는 여백과 상관없이 크기를 맞춘다.

**직접 검사하기**

```powershell
.\.venv\Scripts\python.exe scripts\check_lite.py out --overlay out\overlay
```

`.ply`를 `ply.w2c`와 `intrinsics`로 렌더해 `_input.png`와 겹쳐 보고, 사진마다 마스크 IoU와 위치·방향·크기 오차를 적는다.

## 6. 시간과 메모리

RTX 5060 Ti 16 GB, RAM 16 GB에서 쟀다.

| | |
|---|---|
| 사진 한 장 | 15 ~ 20초. 생성 약 13초, 카메라 맞추기 보통 3~4초(최대 7초) |
| 모델 올리기 | 약 70초(처음 한 번) |
| 첫 사진 | 약 45초. 설치 뒤 맨 처음 실행에서는 컴파일 때문에 몇 분 걸린다 |
| VRAM 최대 | 4.7 GiB(텐서 기준). `nvidia-smi`에는 더 크게 보인다 |

## 7. 코드 검사

```powershell
.\.venv\Scripts\python.exe scripts\check_lite_wrapper.py
```

이 모듈을 거쳐도 `.ply`가 바이트까지 같은지, 큰 사진 속 물체와 마스크를 넣었을 때 `crop.box`가 맞는지, 잘못된 마스크를
거절하는지, `close()`가 GPU 메모리를 돌려주는지 본다.
