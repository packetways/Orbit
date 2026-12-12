# idol-compress

Idol(사진 1장 → 3D 가우시안 스플래팅, [speridlabs/idol](https://huggingface.co/speridlabs/idol), Apache-2.0)의
디퓨전 연산량을 줄이고, 원본 대비 속도·메모리·품질 변화를 같은 측정 하네스로 수치화하는 프로젝트.
기준 측정 PC: Windows, RTX 5060 Ti 16GB, RAM 16GB.

**학습한 모델: [huggingface.co/yoon57296/idol-fewstep](https://huggingface.co/yoon57296/idol-fewstep)** (5스텝, 10스텝 학생)

## 결과 보고서 (2026-12-11)

### 요약

Idol은 사진 한 장으로 3D를 만드는 데 66초가 걸리고, 그 97%를 디퓨전 모델(DiT)이 쓴다. 두 가지 방법으로 줄였다.

- **학습 없이 5.7배**: 8비트 양자화(int8)와 10스텝을 겹쳤다. 66.5초가 11.7초가 되고, 원본과의 차이가 가장 작다. **기본으로 권한다.**
  다만 두 사람이 눈으로 매긴 블라인드 비교(20장)에서는 10스텝 학생과 구별되지 않았고, 1~2점 네 개가 모두 이 설정에서
  나왔다([눈으로 본 블라인드 비교](#눈으로-본-블라인드-비교)).
- **학습해서 13.7배**: 원본의 50스텝을 5스텝으로 따라 하는 학생 모델을 학습했다. 4.9초가 걸리고, 속도가 비슷한 학습 없는
  3스텝보다 40장 중 32장에서 낫다. 40개 중 4개를 원본과 다른 방향으로 놓는다. **속도가 먼저일 때 쓴다.**

![평가 사진 8장을 다섯 가지 설정으로 만든 결과](results/grids/report.png)

모든 물체를 같은 카메라로 찍었다. 이 8장에서 5스텝 학생은 의자와 스쿠터를, 10스텝 학생은 의자를 원본과 다른 방향으로 놓았다.
학습 없이 3스텝으로 줄이면 색과 모양이 무너진다.

![40장 중 방향이 돌아간 물체와 가장 나쁜 물체](results/grids/full_examples.png)

40장 중 일부러 고른 나쁜 경우다. 학생은 모양은 온전한데 방향이 다르고, 학습 없는 5스텝과 3스텝은 물체가 무너지기도 한다(흰 의자,
덤벨).

### 수치

평가 사진 40장 전부의 평균이다(시간은 중앙값, 시드 42, 학습에 쓰지 않은 사진). LPIPS와 IoU는 같은 시드의 원본 50스텝 결과를
8방향에서 찍어 비교한 값이고, "사진과 닮은 정도"는 원본과 상관없이 입력 사진과 비교한 CLIP 점수다.

| 설정 | DiT 계산 횟수 | 시간 | 속도 | 최대 VRAM | LPIPS 평균 / 중앙값 ↓ | IoU ↑ | 사진과 닮은 정도 ↑ |
|---|---|---|---|---|---|---|---|
| 원본 50스텝 | 100 | 66.5초 | 1배 | 5.01 GiB | 0 | 1 | 0.873 |
| 학습 없는 20스텝 (`steps20`) | 40 | 28.1초 | 2.4배 | 5.01 GiB | 0.033 / 0.021 | 0.916 | 0.870 |
| int8 + 20스텝 (`int8_steps20`) | 40 (int8) | 23.4초 | 2.8배 | 4.71 GiB | 0.038 / 0.022 | 0.902 | 0.869 |
| **int8 + 10스텝** (`int8_steps10`) | 20 (int8) | **11.7초** | **5.7배** | **4.71 GiB** | **0.060 / 0.041** | **0.858** | 0.862 |
| 10스텝 학생 (`distill2_k10`) | 10 | 8.1초 | 8.2배 | 5.19 GiB | 0.066 / 0.053 | 0.848 | 0.875 |
| 10스텝 학생 + int8 (`distill2_k10_int8`) | 10 (int8) | 7.0초 | 9.6배 | 4.71 GiB | 0.066 / 0.053 | 0.847 | 0.875 |
| 학습 없는 5스텝 (`steps5`) | 10 | 8.1초 | 8.2배 | 5.01 GiB | 0.090 / 0.081 | 0.828 | 0.825 |
| **5스텝 학생** (`distill2_k5`) | 5 | **4.9초** | **13.7배** | 5.19 GiB | 0.074 / 0.056 | 0.821 | 0.874 |
| 5스텝 학생 + int8 (`distill2_k5_int8`) | 5 (int8) | 4.6초 | 14.3배 | 4.71 GiB | 0.074 / 0.056 | 0.821 | 0.874 |
| 학습 없는 3스텝 (`steps3`) | 6 | 5.4초 | 12.2배 | 5.01 GiB | 0.121 / 0.111 | 0.787 | 0.753 |

DiT 계산 횟수는 물체 하나를 만들 때 DiT를 몇 번 돌리는지다. 원본은 스텝마다 가이던스 때문에 두 번 돌리고, 학생은 가이던스를
가중치에 넣어서 한 번만 돌린다. 한 번에 약 23.6 TFLOP이고, 그 1/3인 선형층을 int8로 계산하면 같은 계산이 더 빨리 끝난다
(계산량 자체는 그대로다).

"낫다"의 기준은 결과를 보기 전에 정했다. LPIPS 평균과 중앙값이 둘 다 낮고, 이미지별로 절반 넘게 이기고, 원본과 비교한 CLIP
평균이 낮지 않아야 한다.

- LPIPS의 크기를 가늠하는 기준: 원본도 시드만 바꾸면 0.108 달라진다(8장).
- **5스텝 학생은 학습 없는 3스텝보다 낫다.** 세 조건을 모두 만족한다(40장 중 32장에서 이김).
- **10스텝 학생은 학습 없는 5스텝보다 낫다.** 세 조건을 모두 만족한다(40장 중 32장). 처음 8장으로 쟀을 때는 확실히 말할 수 없었다.
  그 8장에는 학생이 돌려 놓은 물체가 많았고 학습 없는 설정이 무너지는 물체는 없었다. 그 8장만 다시 재도 값은 같다.
- **int8 + 10스텝과 10스텝 학생은 차이가 작다.** LPIPS 평균 차이 0.006은 40장으로는 우연과 구별되지 않고, 이미지별로는 int8이
  27장에서 낫다. 이 비교는 기준을 미리 정하지 않았다. 눈으로 봐도 둘은 구별되지 않았다(아래).
- **학생이 크게 지는 물체는 대부분 방향만 다르다.** 결과를 5도씩 돌려 원본에 맞춰 보면 45도 넘게 돌아간 물체가 5스텝 학생 4개,
  10스텝 학생 3개, int8 + 10스텝 3개, 학습 없는 5스텝 1개다. 무너진 물체는 돌려도 맞지 않아 이 수에 들지 않는다.
- **학생에 int8을 얹어도 품질은 그대로다.** 미리 정한 기준(LPIPS 평균이 0.005보다 많이 나빠지지 않고 더 빠를 것)을 둘 다
  만족한다. LPIPS 평균 차이는 10스텝 학생 +0.0003, 5스텝 학생 −0.0002이고, 돌아간 물체도 같다. 10스텝 학생은 1.2초, 5스텝
  학생은 0.2초 빨라진다. 5스텝에서 덜 주는 것은 DiT가 전체 시간에서 차지하는 몫이 작아서다.
- **품질이 먼저라면 학습 없는 20스텝이 원본에 가장 가깝다.** LPIPS가 10스텝 학생의 절반이고, 45도 넘게 돌아간 물체는
  1개뿐이다. 대신 2.4배밖에 빨라지지 않아 프로젝트 목표(5배 이상)에 못 미친다. int8을 얹으면 2.8배가 되지만 40장 중 두 장
  (향수병, 튤립 의자)에서 모양이나 방향이 달라져 LPIPS 평균이 0.005 나빠진다. 이 둘은 미리 정한 기준 없이 재기만 했다.
- **예측 카메라의 방향은 학생이 정확하다.** 좌우 오차의 중앙값이 5스텝 학생 3도, 10스텝 학생 5도, int8 + 10스텝 23도다(20스텝 3도, int8 + 20스텝 3.5도).
  경량 Idol은 만든 뒤 카메라를 사진에 다시 맞추므로 이 차이가 결과에 그대로 나오지는 않는다.

### 눈으로 본 블라인드 비교

두 사람이 그림 20장(평가 사진 40장 중 짝수 번째)을 어느 설정인지 모르는 채 따로 보고, 설정마다 1~5점을 매겼다. 5점은
원본과 구별되지 않는다는 뜻이다. 세 설정을 A, B, C에 놓는 순서는 그림마다 무작위였고, 두 사람이 다 낸 뒤 정답표를 열었다.
그림과 채점 방법은 [results/blind](results/blind/README.md)에 있다.

| 설정 | 평균 점수 (채점자 1 / 2) | 둘을 합친 평균 | 3점 이하 (40개 중) | 1~2점 | 이 20장의 LPIPS 평균 ↓ |
|---|---|---|---|---|---|
| int8 + 10스텝 (`int8_steps10`) | 3.85 / 3.80 | 3.8 | 15 | 4 | 0.065 |
| 10스텝 학생 (`distill2_k10`) | 4.25 / 4.10 | 4.2 | 7 | 0 | 0.058 |
| int8 + 20스텝 (`int8_steps20`) | 4.40 / 4.55 | 4.5 | 3 | 0 | 0.041 |

- 두 사람 모두 평균으로 int8 + 20스텝, 10스텝 학생, int8 + 10스텝 순서를 매겼다.
- 확실한 차이는 하나다. 그림마다 두 사람의 점수를 평균하면 int8 + 20스텝이 int8 + 10스텝보다 11장에서 높고 2장에서
  낮다(7장은 같음, 부호 검정 p = 0.02).
- **10스텝 학생과 int8 + 10스텝은 구별되지 않는다.** 학생이 10장에서 높고 7장에서 낮다(p = 0.63). int8 + 20스텝과
  10스텝 학생도 11장 대 6장으로 구별되지 않는다(p = 0.33).
- **1~2점 네 개는 모두 int8 + 10스텝이고, 방향이 아니라 모양과 색이 틀렸다.** 아홀로틀 머리가 하얗게 바랬고, 바 스툴 다리가
  끊어져 조각이 떠 있고, 배낭 뒷면에 검은 구멍이 났다. 아홀로틀은 LPIPS가 0.051로 평균보다 낮아서 숫자로는 드러나지 않았다.
- 방향이 돌아간 결과는 크게 깎이지 않았다. 90도 돌아간 튤립 의자(int8 + 20스텝)가 4.5점, 65~85도 돌아간 지구본 바(10스텝
  학생, int8 + 20스텝)가 4점이다.
- 이 20장에서는 LPIPS도 같은 순서다. 40장 전체에서는 int8 + 10스텝의 LPIPS가 학생보다 조금 낮았으므로(0.060 대 0.066), 이
  둘의 순서는 어느 사진을 고르느냐에 따라 바뀐다. 점수와 LPIPS의 순위 상관은 −0.52다(점수가 높을수록 LPIPS가 낮다).
- 두 사람의 점수는 전체로는 어느 정도 맞지만(상관 0.51), 10스텝 학생에서는 거의 맞지 않는다(0.05). 학생이 어느 물체에서
  약한지는 두 사람이 다르게 봤다. 예를 들어 아보카도와 성은 학생 결과에 한 사람이 3점, 다른 사람이 5점을 줬다.
- 한계: 두 사람이 20장을 봤고, 무엇을 "낫다"로 볼지는 미리 정하지 않았다. 세 쌍을 견줬으므로 p = 0.02도 여유가 크지 않다.
  그래서 이 결과는 판정이 아니라 참고 자료다. 점수 파일과 정답표는 공개 저장소에 올리지 않는다.
- 요약의 기본 권장(int8 + 10스텝)은 이 결과로 바꾸지 않았다. 최종 설정은 12/18에 이 결과와 위 수치를 함께 보고 정한다.

### 파일 크기 (가우시안 수)

결과 .ply는 가우시안 262,144개에 17.0 MiB다. 웹으로 보내려면 작을수록 좋아서, 10스텝 학생으로 가우시안 수만 줄여 40장을
다시 쟀다. 가우시안 수는 DiT 뒤에서 점을 몇 개 뽑을지만 바꾸므로 시간은 거의 같다.

| 가우시안 수 | .ply 크기 | gzip 후 | LPIPS 원본 대비 (평균 / 중앙값) | LPIPS 262,144개 대비 (평균 / 최대) | CLIP | IoU |
|---|---|---|---|---|---|---|
| 262,144 (기본) | 17.0 MiB | 12.8 MiB | 0.0660 / 0.0530 | 0 | 0.962 | 0.848 |
| 131,072 | 8.5 MiB | 6.4 MiB | 0.0661 / 0.0531 | 0.0030 / 0.0098 | 0.962 | 0.848 |
| 65,536 | 4.3 MiB | 3.2 MiB | 0.0666 / 0.0538 | 0.0061 / 0.0202 | 0.961 | 0.848 |
| 32,768 | 2.1 MiB | 1.6 MiB | 0.0683 / 0.0541 | 0.0119 / 0.0377 | 0.957 | 0.848 |

![가우시안 수를 줄였을 때 가장 많이 변한 물체](results/grids/gaussian_sizes_detail.png)

- 절반(131,072개)까지는 숫자로도 눈으로도 거의 같다. 32,768개에서는 생강빵 집의 창틀과 문 무늬처럼 잔무늬가 번진다.
- 웹 서버의 일반 압축(gzip)은 25%만 줄인다. 3D 가우시안 전용 압축 형식(.spz, .sog, compressed.ply)은 위치·색·크기 값을
  8~16비트로 줄여 저장한다. 공개된 10~20배는 방향별 색 계수가 든 큰 .ply 기준이고, 그 계수가 없는 우리 .ply(가우시안당
  68바이트, 그중 12바이트는 비어 있는 법선)는 4~5배쯤 줄 것으로 추정한다(재지 않음). 가우시안 수를 줄이는 것과 곱해진다.
- 다시 재기: `configs/distill2_k10_g*.yaml`을 `evaluate.py`로 돌린 뒤 `python scripts/gaussian_sizes.py`.

### 방법

> DiT 시간 ≈ 스텝 수 × 가이던스 2배 × 계산 1회 비용

| 줄인 항 | 방법 | 얻은 것 |
|---|---|---|
| 계산 1회 비용 | DiT 선형층을 int8로 계산 ([compression.md](docs/compression.md)) | DiT 1.24배, DiT 가중치 741 → 406 MiB |
| 스텝 수 | 50 → 10스텝, 학습 없음 | 4.4배 |
| 스텝 수와 가이던스 | 증류: 원본이 50스텝 동안 지나간 경로를 저장하고, 학생이 여러 스텝을 한 번에 건너뛰게 학습 ([distillation.md](docs/distillation.md)) | 5스텝에 스텝당 계산 1번 |

학습에는 생성 이미지 999장과 Idol 예제 54장으로 만든 경로 1,053개를 썼다(검증 4개 포함). 평가 사진은 학습에 쓰지 않았다. 빌린 RTX
5080 한 대로 경로 생성부터 두 학생의 학습까지 20시간 40분, 약 $8.5가 들었다.

### 실패에서 배운 것

- **첫 학습은 실패했다.** 모든 경로가 같은 시작 노이즈에서 출발해서 학생이 그 노이즈만 배웠다. 검증도 같은 노이즈라 드러나지 않았고,
  다른 시드로 평가하고서야 알았다(10스텝 학생의 LPIPS 0.125, 8장). 이미지마다 노이즈를 다르게 해 다시 학습하니 0.063이 됐다.
- **Idol이 예측한 카메라는 사진과 맞지 않는다.** 원본도 물체를 약 0.67배로 작게 그린다. 모델이 사진을 자른 폭을 거의 무시하기 때문이다.
  그래서 경량 Idol은 만든 물체를 사진에 겹쳐 보며 카메라를 다시 맞춘다. 사진과의 겹침(IoU)이 0.56에서 0.96으로 올랐다(14장)
  ([idol-lite.md](docs/idol-lite.md) 5번).

### 한계

- 품질 비교는 사진 40장에 시드 하나다.
- 원본의 시간은 12/4에 쟀다. 같은 설정을 다른 날 다시 재면 0.7~5% 빨랐다(학습 없는 5스텝 8.5초 → 8.1초). 속도 배수는 그만큼
  부풀었을 수 있다.
- 평가 사진은 모두 배경이 깨끗한 렌더나 생성 이미지다. 실제 사진(CO3D)으로는 아직 재지 않았다.
- 사진에 안 보이는 뒷면은 모델의 추측이다. 원본도 마찬가지다.
- CO3D 카메라 변환은 정답을 아는 가짜 사진으로만 검사했다([co3d-cameras.md](docs/co3d-cameras.md)).

### 직접 써 보기

설치(아래 "빠른 시작")를 마친 뒤 `try_idol.bat`을 더블클릭하면 브라우저에 페이지가 열린다. 사진을 끌어다 놓으면 3D가 되고, 마우스로
돌려 볼 수 있다. 모델을 올리는 데 2~4분 걸리고, 사진은 그 PC 안에서만 처리된다.

명령으로 만들 때:

```powershell
.\.venv\Scripts\python.exe scripts\idol_lite.py --image 사진.jpg --out out      # int8 + 10스텝
```

5스텝 학생은 모델을 먼저 받는다(0.78 GB).

```powershell
.\.venv\Scripts\hf.exe download yoon57296/idol-fewstep k5/student.safetensors --local-dir .cache\distill\runs2
.\.venv\Scripts\python.exe scripts\idol_lite.py --image 사진.jpg --out out --config configs\distill2_k5.yaml
```

표와 그림의 원본 값은 [results/csv/summary.csv](results/csv/summary.csv), 이미지별 회전과 카메라 오차는
[results/csv/full_views.csv](results/csv/full_views.csv)에 있다. 다시 만드는 명령은 `scripts/evaluate.py`, `scripts/compare_full.py`,
`scripts/report_figure.py`다.

### 휴대폰 브라우저용 3D 뷰어 (12/11)

결과 .ply를 브라우저에서 열고 손가락이나 마우스로 돌리고 확대하는 뷰어를 [frontend/viewer/](frontend/viewer/README.md)에
만들었다. 라이브러리는 Spark 2.4.0 + three.js 0.187.0이다(고른 이유: [viewer-choice.md](docs/viewer-choice.md)). 시연장 인터넷이
막혀도 돌도록 라이브러리 파일을 저장소에 같이 둔다(gzip 약 1.1 MiB).

- 처음 시점은 카메라 파일(`_camera.json`)을 읽어 사진을 찍은 방향, 거리, 화각에 맞춘다. 컵케이크, 아보카도, 성 등에서 입력
  사진과 같은 모습으로 서는 것을 눈으로 확인했다.
- 두 결과를 나란히 놓으면 같이 돌고 같이 확대된다. 세로 화면에서는 위아래로 놓인다.
- PC(RTX 5060 Ti, 같은 PC의 브라우저) 측정. 같은 PC에서 받으므로 받는 시간은 와이파이보다 짧다.

| 결과 | 파일 | 받기 | 첫 화면 (불러오기 시작부터) | 자동 회전 중 |
|---|---|---|---|---|
| 빠른 모드, 가우시안 131,072개 | 8.5 MiB | 0.06~0.35초 | 0.27~0.66초 | 60 fps, 가장 긴 프레임 17~18 ms |
| int8 + 20스텝, 262,144개 | 17.0 MiB | 0.6~1.2초 | 0.85~1.4초 | 60 fps, 가장 긴 프레임 18~19 ms |

- 휴대폰에서는 아직 재지 않았다. 같은 와이파이에서 `python scripts/serve_viewer.py --lan`이 출력하는 주소를 휴대폰으로 열면
  화면 아래에 같은 측정값이 나온다.

```powershell
python scripts\viewer_samples.py      # results\outputs의 결과 몇 개를 frontend\samples\로 복사 (커밋 안 함)
python scripts\serve_viewer.py        # http://localhost:8795/viewer/demo.html
```

### 비슷한 물체 추천 v1: 사진의 특징 벡터 (12/11)

사진을 숫자 1,280개로 줄인 요약(특징 벡터)을 만들고, 두 벡터가 가리키는 방향이 얼마나 같은지(코사인 유사도, 1이면 같은 방향,
0 근처면 무관)로 비슷한 물체를 찾는다. 벡터는 Idol이 3D를 만들려고 어차피 계산하는 DINOv3 출력에서 클래스 토큰(사진 전체를
요약하도록 학습된 토큰)을 떼어 길이 1로 맞춘 것이다([embedding.py](src/idol_compress/embedding.py), 형식은
[api.md](docs/api.md) 8절).

- **생성에 붙는 비용:** 생성할 때마다 `<이름>_embedding.json`(7.2 KB)이 같이 나온다. 더 드는 시간은 1~3.5 ms다. 같은 사진의
  .ply는 이 기능을 넣기 전과 바이트까지 같고, 생성 때 저장한 벡터는 따로 계산한 벡터와 같다(코사인 1.000000, 3장).
- **데모 DB:** Idol 데모 예제 94장(Apache-2.0)을 `scripts/similar.py build`로 넣었다. 모델을 올리는 데 81초, 사진 한 장에 0.84초
  (중앙값, 물체 찾기 + DINOv3만)다. DB 파일은 DINOv3 가중치로 만든 것이라 공개 저장소에 올리지 않고, 각자 다시 만든다.
- **결과 그림:** 94장 각각과 가장 비슷한 5장을 [results/grids/similar/](results/grids/similar/)에 두었다
  (`demo94_cls_1.jpg`~`_6.jpg`). 수치로 판정하지 않고 눈으로 본 것만 적는다.

눈으로 본 것:

- **같은 물체를 재질이나 색만 바꾼 것끼리는 아주 높다.** 흰 대리석, 검은 대리석, 금 로고가 0.93~0.97이다. 현미경 두 개는 0.985,
  체스 킹 두 개는 0.956, 컵케이크 두 개는 0.90이다.
- **종류끼리 모인다.** 피규어끼리(0.2~0.75), 의자와 소파끼리, 집 모양끼리(새집, 나무 위 집, 생강빵 집, 성), 로봇 셋이 모인다.
  손잡이 달린 상자(여행 가방 ↔ 도시락 0.45), 기사 ↔ 투구(0.54), 여우 ↔ 코기(0.51)도 짝이 맞는다.
- **이상한 경우 1: DB에 비슷한 것이 없으면 점수가 0.15 아래로 낮고 5개가 거의 아무거나다.** 새 → 눈사람, 불상이 나오고,
  붐박스 → 핸드백, 양철 로봇이 나온다. 향수 → 트로피, 물뿌리개 → 빈백, 스쿠터 → 벨벳 의자, 전동 드릴 → 믹서도 그렇다.
  사진마다 가장 높은 점수의 중앙값은 0.36이고, 가장 낮은 것은 0.07이다.
- **이상한 경우 2: 음식은 서로 잘 안 모인다.** 아보카도의 1위는 망고(0.19)지만 2~5위는 믹서, 아령, 소파, 스쿠터다. 빵은 프레첼
  다음이 헬멧, 지구본 바다.
- **이상한 경우 3: 뜻보다 모양을 본다.** 버섯 → 성, 체스 킹이 나오고, 노란 잠수함 → 둥근 몸에 돌기가 난 지뢰가 나온다.
- **이상한 경우 4: 데모 예제 안에 거의 같은 그림이 있다.** `scene-garden-a`는 이름과 달리 노란 안락의자이고, `nb-armchair`와
  0.993이다.
- **다른 후보(조각 토큰의 평균)와 비교했다.** 상위 5개 중 평균 2.1개만 겹친다. 음식은 더 잘 모인다(아보카도 → 빵, 도넛, 프레첼,
  포도). 하지만 모든 점수가 0.87~0.98에 몰려 "비슷한 것 없음"을 가를 수 없다. 아보카도 → 데이베드, 막대사탕 → 의자 같은
  경우도 있다([demo94_patch_mean_2.jpg](results/grids/similar/demo94_patch_mean_2.jpg)). v1은 클래스 토큰으로 둔다.
- **화면에 쓸 제안(정할 것):** 가장 높은 점수가 낮으면(그림으로는 0.2 아래) 5개를 억지로 보이지 않고 "비슷한 물체 없음"을
  보인다. 0.98을 넘는 것은 같은 그림으로 보고 뺀다. 두 숫자는 그림을 보고 고른 것이지 잰 기준이 아니다.

```powershell
.\.venv\Scripts\python.exe scripts\similar.py build --images third_party\idol-sdk\demo\examples --db results\outputs\embeddings\demo94.npz
.\.venv\Scripts\python.exe scripts\similar.py query --db results\outputs\embeddings\demo94.npz --embedding out\사진_embedding.json
```

### 가우시안 → 메시 → 가벼운 GLB 시험 (12/11, 휴대폰 측정과 최종 판정 남음)

가우시안 결과는 표면이 없는 점 구름이라 일반 3D 프로그램이나 GLB 뷰어에서 열 수 없다. 그래서 표면 있는 삼각형 메시로 바꾸고
면 수를 줄여 가벼운 GLB로 만들 수 있는지 시험한다. 대상은 K=10 학생 결과(`distill2_k10_g131072`) 3개이고, 결과를 보기 전에
고른 기준은 아래와 같다.

| 물체 | 고른 기준 |
|---|---|
| `toy-train` | 빨강·노랑·파랑·나무색이 큰 면으로 뚜렷하다. 색이 빠지거나 섞이면 바로 보인다. |
| `food-gingerbread-house` | 사탕과 아이싱이 잘게 반복된다. 면을 줄일 때 무늬가 먼저 뭉개진다. |
| `fur-bar-stool` | 다리 4개와 발받침 고리가 가늘다. 가는 부분은 표면 만들기와 면 줄이기에서 먼저 끊기거나 구멍이 난다. |

**1단계: 가우시안 → 메시 (TSDF).** 가우시안을 62방향(가로 12 × 높이 5 + 위·아래)에서 512×512로 그려 색과 깊이를 얻는다.
그것을 256³ 칸(한 칸 4.3 mm, 물체 크기 1 기준)에 모아 표면까지의 거리를 기록하고(TSDF), 거리 0인 곳을 삼각형으로 뽑는다
(marching cubes). 점마다 그 자리에서 보인 색을 넣는다([mesh.py](src/idol_compress/mesh.py),
`scripts/gs_to_mesh.py tsdf`). 배경으로 보인 칸은 비어 있다고 표시해 바깥을 깎아 내므로, 결과는 구멍 없이 닫힌 메시가 된다.
같은 그림을 Open3D의 TSDF로도 모아 비교했다.

| 물체 | 면 수 | GLB | 걸린 시간 | 떨어져 떠 있던 조각(지움) | 구멍 난 모서리 | Open3D로 모은 것 |
|---|---:|---:|---:|---|---:|---|
| toy-train | 431,456 | 8.6 MB | 5.4 s | 120개 (면 1,456) | 0 | 409,503면, 구멍 모서리 6,763, 16.7 s |
| food-gingerbread-house | 931,272 | 18.6 MB | 5.7 s | 1,796개 (면 24,072, 2.5%) | 0 | 697,128면, 구멍 모서리 38,196, 236 s |
| fur-bar-stool | 144,272 | 2.9 MB | 2.8 s | 0 | 0 | 146,988면, 구멍 0, 2.5 s |

- 시간은 RTX 5060 Ti에서 62장 그리기(0.1~0.3 s), 칸에 모으기(약 2 s), 삼각형 뽑기(0.5 s), 조각 정리와 색 넣기(0.4~3.3 s)를
  합한 것이다. Open3D 쪽이 오래 걸린 것은 모으기가 아니라(약 2 s로 같다), 구멍과 조각이 많아 정리(trimesh)가 느려서다.
- 전체 면의 0.5%보다 작은 조각은 떠 있는 부스러기로 보고 지웠다. 생강빵 집은 작은 가우시안이 많아 부스러기 조각이 많았다.
- 눈으로 본 것([그림](results/grids/mesh/), 위에서부터 가우시안, 이 방법, Open3D):
  - 기차: 색과 모양이 거의 그대로다. 창문 구멍도 남는다. Open3D 쪽은 창틀에 작은 구멍이 보인다.
  - 생강빵 집: 지붕 사탕과 아이싱은 알아볼 수 있다. 다만 가우시안보다 색이 조금 탁하고 점점이 얼룩진다.
    점 17,620개(3.8%)는 근처에서 보인 색이 없어 회색으로 넣었다(틈 안쪽).
  - 의자: 가는 다리와 고리가 끊기지 않고 이어진다(두 방법 모두).
- 이대로는 GLB가 2.9~18.6 MB로 무겁다. 2단계에서 2만 면과 5천 면으로 줄인다.

```powershell
.\.venv\Scripts\python.exe scripts\gs_to_mesh.py tsdf --open3d
.\.venv\Scripts\python.exe scripts\gs_to_mesh.py figure --methods none --open3d --suffix _step1
```

**2단계: 면 줄이기와 GLB.** 메시의 면을 2만 개와 5천 개로 줄여 GLB로 쓴다. 두 가지 방법으로 줄인다.

- A: Sculta(`sculta-3d@0.4.6`, GPL-3.0)의 `decimate`. 이 저장소에는 Sculta 코드가 없고, 저장소 밖에 설치한 Sculta를 별도
  프로그램으로 실행한다. npm판의 `sculta eval` 명령은 디스크의 파일을 읽지 못하게 막혀 있다("filesystem import disabled in
  sandboxed mode"). 그래서 같은 패키지에 든 MCP 서버(`bin/sculta-mcp.mjs`)에 표준 입출력으로 스크립트를 보낸다.
  Sculta는 점 색을 버린다. 그래서 줄인 메시의 각 점에 원래 메시에서 가장 가까운 점 4개의 색을 거리 가중 평균으로 다시 넣은
  판(`A_sculta_recolour`)도 만든다.
- B: pymeshlab의 QEM 면 줄이기. 점 색을 유지하고, 경계와 위상(구멍·고리 수)도 유지한다. GLB는 trimesh로 썼다(3단계에서
  직접 쓰는 방식으로 바꿨다. 아래 표의 GLB 크기는 바꾸기 전 값이다).
- Draco 압축은 gltf-transform(`@gltf-transform/cli@4.5.1`, MIT, 저장소 밖 설치)의 `draco` 명령으로 한다. 점 색도 함께 압축된다.

**QEM이란:** 모서리 하나를 점 하나로 합쳐 면 2개를 없애는 일을 되풀이한다. 점마다 "원래 주변 면들까지 거리 제곱의 합"을
작은 행렬 하나로 들고 다닌다. 합쳤을 때 이 오차가 가장 작은 모서리부터 합치므로, 평평한 곳은 많이 줄고 각진 곳과 굴곡은
남는다.

**점 색과 텍스처:** 점 색은 점마다 RGB 하나를 붙이고, 삼각형 안은 세 꼭짓점 색을 섞어 칠한다. 그래서 면을 줄이면 색의
세밀함도 같이 줄어든다(5천 면이면 점 약 2,500개, 곧 색 2,500개). 텍스처는 2D 그림을 붙이고 점마다 그림 위 좌표(UV)를 준다.
면이 적어도 색은 그림 해상도만큼 세밀하다. 대신 UV 펼치기와 그림 굽기 단계가 더 필요하고 파일도 커진다. 이번 시험은 점 색만 쓴다.

첫 시도는 1단계의 256³ 메시를 그대로 줄였다. 기차와 의자는 괜찮았지만 생강빵 집은 망가졌다
([그림](results/grids/mesh/food-gingerbread-house_step2_from256.jpg)).

- 256³ 생강빵 집 메시에는 사탕 사이 틈 같은 작은 터널이 1,743개 있다. 터널 수는 V − E + F = 2 − 2g로 구했다.
- 닫힌 메시에서는 면 수 F = 2V + 4g − 4이다. 터널 1,743개를 지키면 점이 거의 없어도 면이 6,968개는 필요하다.
  그래서 5천 면까지 줄일 수 없다. 실제로 B는 17,326면에서, A는 18,484면에서 멈췄다.
- 2만 면에서도 남은 면 대부분이 작은 터널을 지키는 데 쓰여, 집의 모양이 무너졌다.
- pymeshlab을 기본 설정(위상 유지 끔)으로 쓰면 5천 면까지는 줄어든다. 대신 세 면 이상이 한 모서리를 공유하는 깨진 곳이
  생겼다(생강빵 집 374곳, 2만 면에서 966곳). 이를 고치는 기능을 쓰면 면이 지워져 구멍이 났다(2만 면에서 구멍 모서리 1,330).
- Sculta는 한 번에 20만 면까지만 읽는다. 그래서 기차(43만 면)와 생강빵 집(93만 면)은 pymeshlab으로 20만 면까지 먼저
  줄여야 했다.

그래서 면 줄이기의 입력을 **128³ TSDF**(한 칸 8.6 mm)로 바꿨다. 이 메시는 터널이 기차 22개, 생강빵 집 191개, 의자 4개로
줄었다. 세 메시 모두 20만 면 아래라 Sculta가 앞단계 없이 바로 읽는다. 아래 표는 이 입력으로 낸 결과다.

| 물체 (128³ 입력) | 방법 | 면 수 | GLB | Draco GLB | 시간 | 메시 상태 (Sculta 검사 포함) |
|---|---|---:|---:|---:|---:|---|
| 기차 (101,148면, 2.0 MB, Draco 0.26 MB) | B 2만 | 20,000 | 0.40 MB | 66 KB | 1.3 s | 닫힘, 터널 22 그대로 |
| | A 2만 (+색) | 20,000 | 0.40 MB | 65 KB | 0.7 s | 닫힘, 면끼리 뚫고 지나가는 곳 있음 |
| | B 5천 | 5,000 | 0.10 MB | 19 KB | 1.4 s | 닫힘, 면 관통 있음 |
| | A 5천 (+색) | 5,000 | 0.10 MB | 19 KB | 0.7 s | 닫힘, 면 관통 있음 |
| 생강빵 집 (158,160면, 3.2 MB, Draco 0.45 MB) | B 2만 | 20,000 | 0.40 MB | 71 KB | 2.2 s | 닫힘, 면 관통 있음 |
| | A 2만 (+색) | 20,000 | 0.40 MB | 71 KB | 1.2 s | 깨진 모서리 3, 면 관통 있음 |
| | B 5천 | 5,000 | 0.10 MB | 19 KB | 2.4 s | 닫힘, 면 관통 있음 |
| | A 5천 (+색) | 5,000 | 0.10 MB | 19 KB | 1.1 s | 깨진 모서리 3, 면 관통 있음 |
| 의자 (37,252면, 0.75 MB, Draco 85 KB) | B 2만 | 20,000 | 0.40 MB | 55 KB | 0.3 s | 닫힘, 문제 없음 |
| | A 2만 (+색) | 20,000 | 0.40 MB | 52 KB | 0.4 s | 닫힘, 문제 없음 |
| | B 5천 | 5,000 | 0.10 MB | 17 KB | 0.4 s | 닫힘, 문제 없음 |
| | A 5천 (+색) | 5,000 | 0.10 MB | 17 KB | 0.3 s | 닫힘, 문제 없음 |

- GLB 크기는 방법과 상관없이 면 수로 정해진다. 두 방법 모두 같은 형식(점 위치 + 점 색 + 면 번호)으로 썼기 때문이다.
  Sculta가 직접 쓴 GLB는 색이 없는데도 더 크다(기차 2만 0.69 MB, 생강빵 집 2만 1.02 MB). 꼭짓점을 면마다 따로 쓰고
  법선도 넣기 때문이다. 색을 한 가지(회색)로 칠한 판을 Draco로 압축하면 2만 면 기준 33~43 KB다. 압축 뒤에는 점 색이
  크기의 약 40%를 차지한다.
- 시간은 CPU에서 잰 것이다(면 줄이기는 GPU를 쓰지 않는다). B는 메시를 pymeshlab에 넣는 시간까지 포함한다. A는 Node.js와 Sculta를 띄우는
  시간까지 포함하고, Sculta가 실제로 줄이는 데는 0.3~0.9 s가 걸렸다. Draco 압축은 개당 약 0.7 s(Node.js 시작 포함).
- 면이 서로 뚫고 지나가는 곳(self-intersection)은 Sculta의 검사기로 찾았다. B의 결과도 같은 검사기로 확인했다. 기차와
  생강빵 집에서는 두 방법 모두 있고, 의자에서는 둘 다 없다.
- A의 생강빵 집에서 깨진 모서리 3곳은 면을 줄이기 전에 이미 생긴 것이다. Sculta가 메시를 읽어 들일 때 아주 가까운 점들을
  하나로 합치면서 생겼다(같은 128³ 메시를 줄이지 않고 읽기만 해도 3곳이 나온다).
- 면을 줄이지 않고 Draco만 써도 모두 3 MB 아래다(256³: 0.98 / 2.43 / 0.28 MB, 128³: 0.26 / 0.45 / 0.085 MB). 다만 면이
  10만~90만 개면 휴대폰에서 그리기가 무겁다. 이 부분은 3단계에서 휴대폰 뷰어로 확인한다.
- 눈으로 본 것([128³ 입력 그림](results/grids/mesh/food-gingerbread-house_step2_from128.jpg)):
  - 생강빵 집은 2만 면이면 두 방법 모두 지붕 사탕과 창문까지 알아볼 수 있다. 5천 면에서는 집 모양은 남지만 사탕 무늬가
    얼룩으로 바뀐다.
  - 기차는 2만 면에서 두 방법 모두 원래와 거의 같다. 5천 면에서는 B 쪽 색 경계가 번지고, A(+색)가 더 깨끗하다. B는 점을
    합칠 때 색도 섞이지만, A(+색)는 줄인 뒤 원래 메시에서 색을 다시 가져오기 때문이다.

```powershell
.\.venv\Scripts\python.exe scripts\gs_to_mesh.py tsdf --resolution 128 --out results\outputs\mesh128
.\.venv\Scripts\python.exe scripts\gs_to_mesh.py decimate --out results\outputs\mesh128 --faces 20000 5000 `
    --sculta "node|<sculta-3d 설치 폴더>/bin/sculta-mcp.mjs" --gltf-transform "node|<@gltf-transform/cli 설치 폴더>/bin/cli.js"
```

**3단계: 비교표, 같은 4방향 그림, 휴대폰 뷰어.**

먼저 GLB를 쓰는 방식을 고쳤다. 2단계의 GLB를 보통의 three.js 페이지(GLTFLoader)로 열어 보니 색이 어둡고 탁했다.

- trimesh가 쓴 GLB에는 재질이 없다. 그러면 뷰어는 glTF 기본값인 흰 금속을 쓴다. 금속은 주변 빛을 비춰 보이므로, 주변 빛이
  없는 뷰어에서는 거의 검게 나온다.
- glTF는 점 색을 선형 빛 값으로 읽는다. 그런데 sRGB 값(화면에 보이는 값)이 그대로 들어가 있었다.

그래서 GLB를 직접 쓰도록 바꿨다([mesh.py](src/idol_compress/mesh.py)의 `write_glb`).

- 재질은 빛 계산 없이 색을 그대로 보이는 것(`KHR_materials_unlit`)을 쓴다. 점 색이 이미 가우시안을 그린 빛 아래에서 본
  색이기 때문이다.
- 점 색은 선형 값으로 바꿔 넣는다.
- 점이 65,536개보다 적으면 면 번호를 16비트로 쓴다.
- 색이 없는 A는 회색 무광 재질로 써서, 뷰어가 음영을 넣는다.

Khronos glTF-Validator(`gltf-transform validate`)로 검사했고 오류와 경고가 없었다. 2만 면 GLB는 0.40 MB에서 0.28 MB로 줄었고,
Draco 크기는 거의 그대로다. 8비트 선형 색은 아주 어두운 쪽 단계가 성기다(sRGB 40 근처에서 3~4씩 뛴다). 의자 다리의 검은색에서는
눈에 띄지 않았다. 2단계와 같은 명령으로 다시 만든 결과는 아래와 같다. 면 수와 메시 상태는 2단계와 같다.

| 물체 | 방법 | 면 | GLB | Draco GLB | 색 | 시간 | 메시 상태 |
|---|---|---:|---:|---:|---|---:|---|
| 기차 | 줄이기 전 (TSDF 128³) | 101,148 | 1.42 MB | 245 KB | 있음 | 6.9 s (GPU) | 닫힘, 터널 22 |
| | B pymeshlab | 20,000 | 280 KB | 63 KB | 있음 | 3.9 s | 닫힘, 터널 22 |
| | A Sculta | 20,000 | 240 KB | 39 KB | 없음 (Sculta가 버림) | 1.2 s | 닫힘, 면 관통 |
| | A Sculta + 색 다시 입힘 | 20,000 | 280 KB | 62 KB | 다시 입힘 | 1.3 s | 닫힘, 면 관통 |
| | B pymeshlab | 5,000 | 70 KB | 18 KB | 있음 | 1.7 s | 닫힘 |
| | A Sculta + 색 다시 입힘 | 5,000 | 70 KB | 18 KB | 다시 입힘 | 0.9 s | 닫힘, 면 관통 |
| 생강빵 집 | 줄이기 전 (TSDF 128³) | 158,160 | **3.16 MB** | 447 KB | 있음 | 1.2 s (GPU) | 닫힘, 터널 191 |
| | B pymeshlab | 20,000 | 275 KB | 71 KB | 있음 | 2.6 s | 닫힘 |
| | A Sculta + 색 다시 입힘 | 20,000 | 275 KB | 72 KB | 다시 입힘 | 1.4 s | 깨진 모서리 3 |
| | B pymeshlab | 5,000 | 65 KB | 19 KB | 있음 | 2.8 s | 닫힘 |
| | A Sculta + 색 다시 입힘 | 5,000 | 65 KB | 19 KB | 다시 입힘 | 1.5 s | 깨진 모서리 3 |
| 의자 | 줄이기 전 (TSDF 128³) | 37,252 | 523 KB | 77 KB | 있음 | 0.5 s (GPU) | 닫힘, 터널 4 |
| | B pymeshlab | 20,000 | 281 KB | 51 KB | 있음 | 0.4 s | 닫힘 |
| | A Sculta + 색 다시 입힘 | 20,000 | 281 KB | 48 KB | 다시 입힘 | 0.5 s | 닫힘 |
| | B pymeshlab | 5,000 | 71 KB | 16 KB | 있음 | 0.5 s | 닫힘 |
| | A Sculta + 색 다시 입힘 | 5,000 | 71 KB | 16 KB | 다시 입힘 | 0.5 s | 닫힘 |

- 표는 `gs_to_mesh.py table`이 `decimate.json`에서 뽑는다. 색 없는 A는 5천 면 기준 56~61 KB(Draco 11~12 KB)이고, 나머지 행은
  표에서 뺐다.
- "면 관통"은 Sculta의 검사 결과로, A의 로그에만 있다. B도 2단계에서 같은 검사기로 보면 기차와 생강빵 집에 면 관통이 있었다.
- 시간은 한 번 잰 값이라 흔들린다. 기차는 처음 실행이라 준비 시간이 들어갔다(2단계에서는 TSDF 2.2 s, B 2만 1.3 s).

그림은 세 물체 모두 같은 4방향이다. 사진을 찍은 방향부터 90°씩 돈다. 위에서부터 가우시안, 줄이기 전 메시, 그리고 2만 면과
5천 면 각각 B, A(색 없음), A + 색이다:
[기차](results/grids/mesh/toy-train_step3.jpg), [생강빵 집](results/grids/mesh/food-gingerbread-house_step3.jpg),
[의자](results/grids/mesh/fur-bar-stool_step3.jpg).

눈으로 본 것:

- **기차:** 2만 면은 B와 A + 색 모두 원래와 거의 같다. 5천 면에서는 B의 빨강이 노랑·파랑 쪽으로 번지고, A + 색은 경계가
  깨끗하다.
- **생강빵 집:** 2만 면이면 둘 다 지붕 사탕과 창문을 알아볼 수 있고, A + 색 쪽 사탕 색이 조금 더 또렷하다. 5천 면에서는 둘 다
  사탕이 얼룩이 되지만 집, 지붕, 창문 자리는 남는다.
- **의자:** 5천 면까지 모두 원래와 구별하기 어렵다.
- 줄이기 전 메시부터 가우시안보다 색이 조금 탁하다(1단계에서 본 것). 면을 줄이면 거기서 더 잃는다.
- A + 색이 더 또렷한 이유: B는 점을 합칠 때 색도 평균 내므로 줄일수록 번진다. A + 색은 줄인 뒤 원래 메시에서 색을 다시
  가져온다. 그래서 B로 줄인 다음 색만 다시 입히는 조합(B + 색)도 시험했다(아래).

**B + 색 다시 입히기.** B로 줄인 메시는 그대로 두고, 점마다 줄이기 전 메시에서 가장 가까운 점 4개의 색을 거리 가중 평균으로
다시 넣는다(A + 색과 같은 방법). 면, GLB 크기, 메시 상태는 B와 같고, 더 드는 시간은 0.1 s 안쪽이다.

눈대중을 넘으려고 수치로도 쟀다(`gs_to_mesh.py score`). 메시를 8방향(45°마다, 20° 위)에서 빛 없이 512×512로 그려
줄이기 전 메시와 비교한다. 두 가지를 따로 본다.

- 색: 둘 다 물체가 보이는 픽셀에서 잰 PSNR(높을수록 같다).
- 윤곽: 한쪽에만 물체가 보이는 픽셀의 비율. 가는 부분이 한 픽셀만 움직여도 PSNR이 크게 떨어지므로 따로 본다.

| 물체 | 면 | 색 PSNR: B | B + 색 | A + 색 | 윤곽 차이: B (= B + 색) | A + 색 |
|---|---:|---:|---:|---:|---:|---:|
| 기차 | 20,000 | 31.2 | **33.9** | 33.7 | 0.25% | 0.23% |
| | 5,000 | 24.7 | **27.4** | 27.4 | 0.73% | 0.90% |
| 생강빵 집 | 20,000 | 22.3 | **24.7** | 24.1 | 0.44% | 0.54% |
| | 5,000 | 17.2 | **18.6** | 18.3 | 1.59% | 2.01% |
| 의자 | 20,000 | 44.8 | **46.8** | 44.8 | 0.43% | 0.19% |
| | 5,000 | 36.0 | **39.5** | 38.3 | 1.77% | 1.51% |

- 색은 여섯 경우 모두 B + 색이 가장 좋다. B보다 1.4~3.5 dB, A + 색보다 0.1~2.0 dB 높다.
- 윤곽은 의자에서 A가 낫다. 가는 다리의 테두리가 B에서 조금 더 움직인다. 그림으로는 구별이 안 된다.
- 가우시안과 직접 비교한 PSNR(색과 윤곽을 같이 봄)에서도 B + 색이 기차와 생강빵 집에서 B보다 0.4~1.0 dB 높다. 의자는
  세 방법이 15.1~15.5 dB로 비슷하다. 가우시안과 메시는 다리 굵기부터 달라서 이 값은 물체끼리 비교하지 않는다.
- 아래 그림에서도 기차 5천 면의 번진 빨강이 B + 색에서 사라진다. 생강빵 집 2만 면의 사탕도 B보다 또렷하다.

그림은 모두 같은 4방향(사진을 찍은 방향부터 90°씩)이다. 위에서부터 가우시안, 줄이기 전 메시, 2만 면의 B · B + 색 · A + 색,
5천 면의 B · B + 색 · A + 색이다. 왼쪽 글자는 면 수와 GLB 크기다.

![기차: 가우시안, 줄이기 전 메시, 2만 면과 5천 면의 B, B + 색, A + 색](results/grids/mesh/toy-train_recolour.jpg)

![생강빵 집: 같은 순서](results/grids/mesh/food-gingerbread-house_recolour.jpg)

![의자: 같은 순서](results/grids/mesh/fur-bar-stool_recolour.jpg)

**휴대폰 GLB 뷰어:** [frontend/viewer/glb.html](frontend/viewer/glb.html)을 만들었다.

- 보통의 three.js 페이지처럼 GLTFLoader와 DRACOLoader로 GLB를 연다. 재질은 파일에 든 것을 그대로 쓴다.
- 읽는 파일 6개(three.js 0.187.0, 0.44 MB)를 [frontend/vendor](frontend/vendor/README.md)에 더했다. 받은 뒤 크기와 SHA-256이
  jsDelivr 목록과 같은지 확인했다. Draco 해독기는 Apache-2.0, 나머지는 MIT다.
- 할 수 있는 것: 예제(물체 3 × 방법 × 면 수 × Draco 여부, B + 색과 C + 색을 더해 66개) 고르기, 파일 열기, 자동 회전, "빛 비추기"(모양을 보려고
  카메라 쪽에서 빛을 비춤).
- 화면 아래에 받기, 풀기(Draco 해독 포함), 첫 화면, fps, 가장 긴 프레임, 면·점 수, 파일 크기가 나온다.

PC 브라우저에서 휴대폰 화면 크기(375×812)로 흉내 내 확인한 것:

- 66개(B + 색, C + 색 각 12개 포함) 모두 열렸고, 면 수와 색 유무가 파일과 같았다.
- 풀기 시간은 Draco 없는 GLB가 0~3 ms, Draco GLB가 2~59 ms다. 줄이기 전 10만~16만 면 메시가 가장 오래 걸렸다.
- 첫 화면은 70~130 ms였고, 60 fps(화면 한계)였다.
- 진짜 휴대폰에서는 아직 재지 않았다.

**기준과 비교:** 결과를 보기 전에 정한 기준은 GLB 3 MB 이하, 색 유지, 물체를 알아볼 수 있음이다.

| | 기차 | 생강빵 집 | 의자 |
|---|---|---|---|
| 2만 면, B · B + 색 · A + 색 (GLB 0.28 MB, Draco 48~72 KB) | 충족 | 충족 | 충족 |
| 5천 면, B · B + 색 · A + 색 (GLB 65~71 KB, Draco 16~19 KB) | 충족 (B만 색 경계 번짐) | 경계선: 집은 알아보지만 사탕 무늬가 얼룩 | 충족 |
| A만 (색 없음) | 미달 (색) | 미달 (색) | 미달 (색) |
| 줄이기 전 메시 | 충족 (1.42 MB) | 일반 GLB는 3.16 MB로 초과, Draco면 447 KB로 충족 | 충족 (0.52 MB) |

제안은 **B + 색, 2만 면, Draco**(50~71 KB)를 기본 후보로 두는 것이었다. 12/12부터는 라이선스 때문에 같은 방식으로 Open3D를
쓰는 **C + 색, 2만 면, Draco**(48~72 KB)로 바꿨다(아래 "pymeshlab 대신 Open3D"). 최종 판정은 휴대폰에서 직접 본 뒤 팀이
한다. B + 색을 고른 이유는 아래와 같다.

- 크기와 시간은 세 방법이 거의 같다.
- B + 색은 파이썬 안에서 끝나고 색이 가장 좋다.
- A는 Node.js와 저장소 밖 GPL 프로그램이 필요하다. 20만 면 제한이 있고, 생강빵 집에서는 읽어 들일 때 깨진 모서리 3곳이
  생긴다. 가는 부분의 윤곽은 A가 조금 낫다(의자).

**가우시안과 비교하면:** 눈으로 보면 가우시안이 가장 좋다(위 그림 맨 윗줄). 수치도 같다. 빛 없이 8방향에서 그려 가우시안과
비교한 PSNR은 줄이기 전 메시부터 기차 24.8, 생강빵 집 19.2, 의자 15.3 dB이다. B + 색 2만 면은 거기서 0.1~1.9 dB 더
떨어진다. 이유는 셋이다.

- 128³ 칸(한 칸 8.6 mm)보다 작은 모양은 표면으로 옮겨지지 않는다(사탕 모서리, 창틀).
- 점 색은 점 하나에 색 하나라, 2만 면이면 색이 약 1만 개다. 가우시안은 131,072개가 각자 색을 가진다.
- 가우시안은 가장자리가 부드럽게 겹쳐 보인다. 메시는 단단한 면이라 흐릿한 테두리나 보송한 겉면을 그대로 옮기지 못한다.

대신 크기가 크게 다르다. 가우시안 결과(.ply)는 8.5 MiB이고, B + 색 2만 면 Draco GLB는 50~71 KB로 약 120~180분의 1이다.
그래서 메시는 화질이 아니라 호환성을 위한 것이다. 가우시안을 열 수 없는 곳(일반 3D 프로그램, 게임 엔진, AR 보기, 3D 출력)에
GLB로 내보내는 용도다. 웹 화면에서 보여 주기에는 가우시안 뷰어가 낫다. 메시를 어디에 쓸지는 팀이 정한다.

**pymeshlab 대신 Open3D (12/12).** pymeshlab은 GPL-3.0이고, B는 저장소 코드가 이를 라이브러리로 직접 불러온다. A의 Sculta는
저장소 밖에서 따로 실행되는 프로그램으로만 썼으니, B도 같은 기준으로 다시 봤다. 법률 판단은 하지 않고 확인한 사실과 선택지만
적는다.

- pymeshlab 2025.7.post1의 라이선스는 GPL-3.0이다(PyPI 정보 "GPL3"). 이 저장소는 Apache-2.0이다.
- pymeshlab을 불러오는 곳은 `scripts/gs_to_mesh.py`의 `decimate_meshlab` 한 곳뿐이다(그 함수 안에서 불러온다).
  본체 패키지 `src/idol_compress`와 `frontend`는 불러오지 않는다.
- 다만 `requirements.txt`에 들어 있어서, 설치하면 같이 깔린다. 저장소에는 pymeshlab의 코드나 실행 파일이 없다.

대체 후보로 이미 설치돼 있는 Open3D 0.20(MIT)의 `simplify_quadric_decimation`을 시험했다(C). 모양만 줄이고 색은 B + 색과 같은
방법으로 다시 입힌다. fast-simplification(MIT, trimesh의 면 줄이기도 이것을 쓴다)은 설치가 필요해서 시험하지 않았다.

| 물체 | 면 | 색 PSNR: B + 색 / C + 색 | 차이 | 윤곽 차이: B + 색 / C + 색 | Draco GLB: B + 색 / C + 색 | 시간: B + 색 / C + 색 |
|---|---:|---:|---:|---:|---:|---:|
| 기차 | 20,000 | 33.9 / 33.7 | −0.25 dB | 0.25% / 0.23% | 62 / 62 KB | 3.8 / 1.6 s |
| 생강빵 집 | 20,000 | 24.7 / 24.3 | −0.48 dB | 0.44% / 0.54% | 71 / 72 KB | 2.3 / 1.4 s |
| 의자 | 20,000 | 46.8 / 44.6 | **−2.23 dB** | 0.43% / 0.19% | 50 / 48 KB | 0.3 / 0.1 s |
| 기차 | 5,000 | 27.4 / 27.1 | −0.34 dB | 0.73% / 0.92% | 18 / 18 KB | 1.5 / 0.8 s |
| 생강빵 집 | 5,000 | 18.6 / 18.5 | −0.07 dB | 1.59% / 2.05% | 19 / 19 KB | 2.8 / 1.5 s |
| 의자 | 5,000 | 39.5 / 38.8 | −0.74 dB | 1.77% / 1.50% | 16 / 16 KB | 0.5 / 0.2 s |

- 메시 상태는 둘이 같다. 닫혀 있고, 한 덩어리이고, 줄이기 전과 같은 수의 터널(22 · 191 · 4)을 유지한다. 일반 GLB 크기도 같다.
- 면끼리 뚫고 지나가는 곳은 줄이기 전 메시에 이미 있다(기차, 생강빵 집). 기차에서 B는 이것이 없어졌고, C는 남았다.
- 기준은 2만 면에서 색 PSNR 차이 0.5 dB 안쪽이다. 기차와 생강빵 집은 안쪽이고, 의자는 2.2 dB 차이로 밖이다. 그래서
  바로 바꾸지 않고 팀 결정으로 넘겼다.
- 의자는 둘 다 44 dB가 넘는다. 아래 그림에서도 두 줄이 구별되지 않는다. 윤곽은 C가 더 가깝고(0.19% 대 0.43%), 가우시안과
  비교한 PSNR도 C가 조금 높다(15.36 대 15.20 dB).

선택지:

- 가. C로 바꾸고 `requirements.txt`에서 pymeshlab을 뺀다. B는 비교용으로 스크립트에만 남긴다(pymeshlab을 따로 깔았을
  때만 돈다). 의자의 차이는 받아들인다. 제안하는 쪽이다. C가 더 빠르고, Open3D는 이미 쓰고 있다.
- 나. B + 색을 유지하되 떼어 둔다. pymeshlab을 `requirements.txt`에서 빼서 따로 설치하게 한다. GLB 변환은 지금처럼 별도
  스크립트로만 둔다. 서버는 그 스크립트를 따로 실행해 결과 파일만 받고, pymeshlab을 직접 불러오지 않는다.
- 다. fast-simplification을 설치해 더 시험한다. C와 같은 계열(QEM)이라 결과가 크게 다르지 않을 수 있다.

**12/12 결정: 가.** `requirements.txt`에서 pymeshlab을 뺐다. `decimate`는 C를 먼저 만들고, B는 pymeshlab이 따로 깔려 있을
때만 만든다(없으면 건너뛴다고 출력한다). pymeshlab 없이 `decimate`가 C까지 끝나는 것을 확인했다. 위 표의 B 값은 기록으로
남긴다.

**3D 프린터용 STL (12/12).** 내려받기는 GLB(색 있음, 3D 프로그램용)와 STL(3D 프린터용) 둘 다 준다.
`decimate`는 C를 `<이름>_C_open3d_recolour_<면 수>.stl`로도 쓴다(`meshing.write_stl`).

- STL은 모양만 담고 색이 없다. 단위도 없어서 슬라이서가 숫자를 mm로 읽는다.
- Idol의 좌표는 1 안팎이라 그대로 두면 1 mm짜리가 된다. 그래서 가장 긴 변을 100 mm로 맞춘다(`--stl-size`).
  가로·세로는 가운데로 옮기고, 바닥은 z = 0에 둔다. Idol 좌표가 이미 z가 위라 프린터와 같다.
- 면 방향은 바깥쪽 그대로 두고, 면마다 그 방향의 법선을 적는다.
- 2만 면이면 1.0 MB다(압축 없음).
- 다시 읽어 확인한 것(기차, 생강빵 집, 의자): 닫힌 메시이고, 부피가 양수(면이 바깥을 향함)이고, 바닥이 z = 0이다. 적은
  법선이 면 방향과 모두 맞았다. 의자는 58 × 56 × 100 mm다.
- 아직 확인하지 않은 것: 실제 슬라이서와 프린트, 그리고 가는 부분(의자 다리)이 100 mm 크기에서 노즐 굵기보다 굵은지.

그림은 같은 4방향에서 위부터 가우시안, 줄이기 전 메시, 2만 면 B + 색 · C + 색, 5천 면 B + 색 · C + 색이다.

![의자: 가우시안, 줄이기 전 메시, 2만 면과 5천 면의 B + 색, C + 색](results/grids/mesh/fur-bar-stool_open3d.jpg)

![기차: 같은 순서](results/grids/mesh/toy-train_open3d.jpg)

![생강빵 집: 같은 순서](results/grids/mesh/food-gingerbread-house_open3d.jpg)

```powershell
.\.venv\Scripts\python.exe scripts\gs_to_mesh.py table --out results\outputs\mesh128
.\.venv\Scripts\python.exe scripts\gs_to_mesh.py figure --out results\outputs\mesh128 --methods B_meshlab A_sculta A_sculta_recolour --size 240 --suffix _step3
.\.venv\Scripts\python.exe scripts\gs_to_mesh.py figure --out results\outputs\mesh128 --methods B_meshlab B_meshlab_recolour A_sculta_recolour --size 240 --suffix _recolour
.\.venv\Scripts\python.exe scripts\gs_to_mesh.py figure --out results\outputs\mesh128 --methods B_meshlab_recolour C_open3d_recolour --suffix _open3d
.\.venv\Scripts\python.exe scripts\gs_to_mesh.py score --out results\outputs\mesh128 --size 512
.\.venv\Scripts\python.exe scripts\viewer_samples.py --mesh results\outputs\mesh128 --only-mesh   # GLB를 frontend\samples\mesh로 (커밋 안 함)
.\.venv\Scripts\python.exe scripts\serve_viewer.py --lan --port 8796   # 휴대폰에서 출력된 주소의 /viewer/glb.html
```

### 가짜 백엔드 (12/12)

휴대폰 화면을 백엔드보다 먼저 만들려고 [docs/api.md](docs/api.md) 초안대로 답하는 가짜 서버를 만들었다
([frontend/mock](frontend/mock/README.md)). 3D는 만들지 않고, 미리 만든 예제 결과 40개 중 하나를 돌려준다. 화면은 진짜
백엔드가 준비되면 주소만 바꾼다.

- 흐름은 진짜와 같다. 사진을 올리면 작업 번호가 바로 오고, 화면이 1초마다 상태를 묻는다(폴링). 작업자 하나가 차례로
  처리하는 것처럼 대기 순번 → 처리 중(배경 지우기 → 3D 만들기 → 카메라 맞추기 → 저장) → 완료로 바뀐다. 빠른 모드는
  한 작업에 8초다.
- 결과에는 가우시안 .ply, 카메라, 입력 사진, 썸네일, 내려받을 GLB·STL, 생성 시간, 모드가 들어 있다. 비슷한 물체 5개는 DINOv3 클래스
  토큰의 코사인 유사도로 미리 계산해 둔다.
- 실패도 흉내 낸다. 파일 이름이나 주소에 표시를 하면 "물체를 찾지 못함"으로 끝난다. 사진이 아닌 파일이나 HEIC는 400,
  60 MB를 넘으면 413, 대기열이 차면 503을 준다.
- 올린 파일은 형식과 크기만 보고 버린다. 저장하지 않는다. 표준 라이브러리만 쓴다.

예제 40개의 메시는 이번에 C + 색(Open3D, 2만 면)으로 만들었다. 모두 닫힌 메시다. Draco GLB는 47~71 KB, STL은 모두
1.0 MB다. STL의 가장 짧은 변은 30~90 mm다. TSDF는 0.4~4.0 s(처음 하나가 가장 오래 걸림), 면 줄이기와 색 입히기는
0.1~1.6 s다.

점검 스크립트(`frontend/mock/check.py`)가 올리기부터 오류까지 30가지를 확인한다. 가짜 서버에서 30개 모두 통과했다.
두 작업을 연달아 올리면 두 번째가 순번 1로 기다렸다가, 단계를 하나씩 거쳐 16 s 안에 둘 다 끝났다. PC 브라우저에서는
다른 주소(뷰어 시험 서버)의 페이지가 CORS 허용을 받아 사진을 올리고, 결과 .ply와 GLB를 지시 10의 두 뷰어로 열었다.
콘솔 오류는 없었다. 같은 점검을 `--base <주소> --real`로 진짜 백엔드에 돌리면 약속을 지키는지 볼 수 있다.

api.md에 더한 것은 결과의 `mesh`(GLB와 STL)와 비슷한 물체의 `camera_url`이다. 둘 다 내려받기 링크가 화면에 열리지
않고 파일로 저장되게 `Content-Disposition: attachment`로 보낸다. 메시를 작업마다 만들지와, 값이 틀린 필드의 응답 코드는
"정할 것"에 넣었다.

```powershell
.\.venv\Scripts\python.exe scripts\gs_to_mesh.py tsdf --objects <이름들> --resolution 128 --out results\outputs\mesh_demo
.\.venv\Scripts\python.exe scripts\gs_to_mesh.py decimate --objects <이름들> --out results\outputs\mesh_demo --faces 20000 --gltf-transform "node|<gltf-transform-cli>/bin/cli.js"
.\.venv\Scripts\python.exe frontend\mock\prepare.py      # frontend\samples\mock\catalog.json (커밋 안 함)
.\.venv\Scripts\python.exe frontend\mock\server.py       # http://localhost:8797
.\.venv\Scripts\python.exe frontend\mock\check.py        # 다른 창에서
```

### 휴대폰 화면 v1 (12/12)

사진을 올려 3D를 보고, 비슷한 물체를 보고, 3D 파일을 내려받는 화면을 Vue로 만들었다([frontend/app](frontend/app/README.md)).
빌드 단계 없이 Vue 3.5.47 파일 하나를 import map으로 불러 쓴다. 3D는 지시 10의 `viewer.js`를 고치지 않고 감싼다. 서버와는
api.md 약속대로만 말하므로, 진짜 백엔드로 갈 때는 `api.js`의 서버 주소만 바꾼다.

![화면 다섯 개: 올리기, 기다리기, 결과, 비슷한 물체 보기, 실패](results/grids/app/app_v1.jpg)

- 화면은 셋이다. ① 사진 고르기·카메라로 찍기와 미리 보기, ② 대기 순번과 처리 단계(실패도 여기서 서버 문장으로 보임),
  ③ 위쪽 절반은 3D(가우시안), 아래는 비슷한 물체 5개와 GLB·STL 내려받기. 동영상 올리기는 "준비 중"이다.
- 비슷한 물체를 누르면 같은 3D 창에 그 물체가 열린다. 휴대폰은 WebGL을 몇 개까지만 허용하므로 뷰어는 하나만 만든다.
  가장 높은 유사도가 0.2 아래면 "비슷한 물체 없음"이다(예제 40개 중 아보카도 등).
- 작업 번호를 주소(`#/job/<번호>`)에 두어, 새로 고침이나 뒤로 가기를 해도 작업을 이어서 묻는다.
- 판정(지시 14, 결과 보기 전에 정한 기준): 휴대폰 크기(375×812)로 놓은 PC 브라우저에서 올리기 → 진행 상태 → 3D →
  비슷한 물체 5개 → GLB·STL 내려받기가 끊김 없이 됐다(가짜 서버, 올리고 11초 뒤 결과). 정상 흐름에서 콘솔 메시지가 없었고,
  `?mock=no_object` 실패와 사진이 아닌 파일의 오류가 알맞은 화면에 보였다. **v1 완료로 적는다.** 진짜 휴대폰(터치, 카메라,
  아이폰 사진 형식)은 아직 재지 않았다.

```powershell
.\.venv\Scripts\python.exe frontend\mock\server.py   # 브라우저로 http://localhost:8797/app/ (실패 화면은 /app/?mock=no_object)
```

## 구조

```
configs/            실행 설정 (YAML). baseline.yaml = 원본 기본값, 나머지는 extends로 차이만 적는다.
                    train_prompts.yaml = 증류 학습 이미지 프롬프트
scripts/            실행 진입점 (evaluate, generate, ab_dit, profile_dit, bench_kernels, check_env,
                    check_wrapper, check_camera, build_gsplat, convert_dinov3,
                    (1-5 증류) make_train_images, make_trajectories, distill, check_distill, check_noise,
                    (경량 Idol) idol_lite, lite_app, check_lite, check_camera_fit, check_co3d_cameras, report_figure,
                    (웹) serve_viewer, viewer_samples, (추천) similar, (메시) gs_to_mesh)
src/idol_compress/  우리 코드: 설정 로딩, 원본을 감싸는 단계별 실행기, (1-3) 측정, (1-4) 압축 기법(compress/),
                    샘플러(samplers.py), DiT만 따로 재는 도구(ditbench.py), Meta판 DINOv3 변환(dinov3_meta.py),
                    (1-5) 스텝 증류(distill/), 추천용 특징 벡터(embedding.py), 가우시안→메시(mesh.py)
frontend/           웹 화면: app/ 휴대폰 화면(Vue, 빌드 없음), viewer/ 3D 뷰어(Spark)와 GLB 시험 페이지, mock/ 가짜 백엔드
                    (api.md대로 답함), vendor/ 같이 두는 라이브러리(MIT, Draco 해독기만 Apache-2.0), samples/ 로컬 예제(커밋 안 함)
results/            csv/ 측정 결과(커밋), grids/ 렌더 비교 그림(커밋), outputs/ .ply 등 생성물(커밋 안 함)
docs/               설치 기록, Idol 구조 노트, 학습 실행 방법, 프런트-백엔드 API 약속 초안(api.md), 웹 3D 뷰어 고르기(viewer-choice.md)
third_party/idol-sdk  원본 추론 코드 (git 서브모듈, 52e558a 고정, 수정 금지)
```

원칙: 원본 코드는 고치지 않는다. 우리 코드는 SDK의 공개 API(`IdolPipeline`, 모델 클래스, `sample_flow`)를
불러서 감싸고, 압축 기법은 불러온 모델 객체에 덧씌운다. `scripts/check_wrapper.py`가 감싼 실행기의 출력이
SDK와 비트 단위로 같은지 확인한다.

## 빠른 시작 (Windows)

```powershell
git clone --recursive https://github.com/packetways/Orbit.git idol-compress; cd idol-compress
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install torch==2.11.0+cu128 torchvision==0.26.0+cu128 --index-url https://download.pytorch.org/whl/cu128
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe scripts\build_gsplat.py      # 렌더러(평가, 카메라 맞추기), 10~20분
git clone https://github.com/facebookresearch/dinov3 .cache\src\dinov3   # Meta 공식 코드 (변환 확인용)
.\.venv\Scripts\python.exe scripts\convert_dinov3.py <Meta에서 받은 dinov3_vith16plus_...pth>   # 아래 설명
.\.venv\Scripts\python.exe scripts\check_env.py         # 전부 OK인지 확인
.\.venv\Scripts\python.exe scripts\generate.py --config configs\baseline.yaml --image third_party\idol-sdk\demo\examples\nb-armchair.webp
```

DINOv3 가중치는 Meta 신청 양식(https://ai.meta.com/resources/models-and-libraries/dinov3-downloads/)으로 받아
`.cache/dinov3-vith16plus`로 변환한다. Hugging Face 저장소 접근이 승인된 계정이라면 변환 대신
`configs/baseline.yaml`의 `encoders.dinov3`를 `facebook/dinov3-vith16plus-pretrain-lvd1689m`로 바꾸고
`hf auth login`해도 된다 (같은 가중치).

**사진을 넣어 3D를 만들기만 하려면 [docs/idol-lite.md](docs/idol-lite.md)를 본다**(DINOv3 신청 방법, 실행 명령, 좌표 기준).

설치 중 막히는 곳과 이유는 [docs/setup-windows.md](docs/setup-windows.md), Idol 구조와 압축 지점은
[docs/idol-architecture.md](docs/idol-architecture.md), 측정 방법과 결과 파일은
[docs/measurement.md](docs/measurement.md), 학습 없는 압축 결과는 [docs/compression.md](docs/compression.md),
스텝 증류 설계와 학습 실행 방법은 [docs/distillation.md](docs/distillation.md), 빌린 GPU(RunPod)에서 증류를 돌리는
방법은 [docs/setup-cloud.md](docs/setup-cloud.md), CO3D 카메라와 맞추는 방법은
[docs/co3d-cameras.md](docs/co3d-cameras.md).

```powershell
.\.venv\Scripts\python.exe scripts\evaluate.py --config configs\baseline.yaml   # 기준값: 40장, 시간·VRAM·품질
```

## 설정 파일

```yaml
extends: baseline.yaml   # 부모 설정 위에 아래 키만 덮어쓴다 (중첩 키는 병합)
name: steps25            # 결과 폴더·CSV에 남는 이름
generation:
  steps: 25
```

압축은 `compress:` 목록으로 켠다(예: `configs/int8.yaml`, 방법별 설명은 [docs/compression.md](docs/compression.md)).
모르는 키는 오류로 멈춘다(오타가 조용히 기본값으로 바뀌지 않게). `configs/dev_stub.yaml`은 DINOv3 대신 임의
토큰을 넣는 배관 시험용이라 수치를 보고하면 안 된다.

## 라이선스와 출처

우리 코드는 Apache-2.0이다([LICENSE](LICENSE), 출처는 [NOTICE](NOTICE)). 쓰거나 거쳐 온 것의 라이선스와 조건은
[docs/licenses.md](docs/licenses.md)에 표로 정리했다.

- 원본 모델과 추론 코드: [speridlabs/idol](https://huggingface.co/speridlabs/idol),
  [idol-sdk](https://github.com/speridlabs/idol-sdk) (Apache-2.0). 고치지 않고 서브모듈로 연결했다. Idol은
  [TripoSplat](https://github.com/VAST-AI-Research/TripoSplat)(MIT)을 바탕으로 한다.
- 사진 인코더의 FLUX.2 VAE와 학습 이미지를 만든
  [FLUX.2 [klein] 4B](https://huggingface.co/black-forest-labs/FLUX.2-klein-4B): Apache-2.0.
- CO3D는 코드와 데이터 모두 CC BY-NC 4.0(비상업)이다. 이 저장소에는 둘 다 없고, 카메라 변환 코드는 새로 썼다.
- **Built with DINOv3.** DINOv3 가중치는 이 저장소에 없다. 쓰는 사람이 Meta에 직접 신청해서 받는다(위 빠른 시작).
- 모델 가중치는 저장소에 넣지 않는다. `configs/int8_steps10.yaml` 같은 학습 없는 압축은 원본 가중치를 자동으로 받아
  실행할 때 압축한다. `configs/distill2_k5.yaml`과 `distill2_k10.yaml`의 학생 가중치는
  [Hugging Face](https://huggingface.co/yoon57296/idol-fewstep)에서 받는다(Apache-2.0). 실패한 첫 학습(`distill_*.yaml`)의 가중치는
  공개하지 않는다.
