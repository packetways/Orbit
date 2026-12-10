# 측정 하네스 (1-3)

압축 기법마다 "얼마나 빨라졌고, 메모리를 얼마나 덜 쓰고, 결과가 원본과 얼마나 달라졌는가"를 **같은 이미지, 같은
시드, 같은 카메라, 같은 계산 방법**으로 재는 장치. 모든 비교표는 이 하네스의 CSV에서만 만든다.

```powershell
# 기준값 (원본, 50스텝, 가우시안 262,144개). 다른 설정보다 먼저, 같은 subset으로 측정한다
.\.venv\Scripts\python.exe scripts\evaluate.py --config configs\baseline.yaml
# 압축 설정: 시간·메모리 측정 후 기준값과 품질 비교
.\.venv\Scripts\python.exe scripts\evaluate.py --config configs\<설정>.yaml
# 빠른 훑어보기: 8장 (configs/eval_set.yaml의 quick 목록). 기준값도 quick으로 한 번 재 두어야 비교된다
.\.venv\Scripts\python.exe scripts\evaluate.py --config configs\<설정>.yaml --subset quick
# 품질만 다시 계산 (저장된 .ply 사용, 생성·시간 측정 생략)
.\.venv\Scripts\python.exe scripts\evaluate.py --config configs\<설정>.yaml --skip-generate
```

**시간을 잴 때는 PC를 비워 둔다.** 게임, 영상 재생 브라우저, 다른 GPU 프로그램이 켜져 있으면 DiT 시간이 2~3배까지
늘어난다(실제로 게임을 켠 채 잰 시범 실행에서 워밍업이 73초 → 209초). 시작 직전 GPU 사용률을 `run_info.csv`에
남기고, 10%를 넘으면 `warning` 열에 표시한다.

## 무엇을 어떻게 재나

### 평가 세트 — `configs/eval_set.yaml`

idol-sdk 저장소의 예제 이미지 40장(Apache-2.0, 저장소에 함께 배포됨). 인물 피규어, 음식, 가구, 생활용품, 장난감,
제품 사진, 로고형 이미지까지 섞어 한쪽에만 유리한 압축이 드러나게 골랐다. `quick`은 그중 8장.
모든 이미지는 실행 설정의 시드(기본 42)로 생성한다. 시드를 고정하면 같은 설정은 같은 결과를 낸다
(`scripts/check_wrapper.py`로 확인).

### 시간 — `runs.csv`의 `*_s` 열

원본 파이프라인을 단계별로 나눠 감싼 `StagedRunner`(`src/idol_compress/runner.py`)가 단계마다 GPU 동기화 후 시간을 잰다.

| 열 | 단계 | 원본 기준 대략 |
|---|---|---|
| `preprocess_s` | BiRefNet 배경 제거 + 1024² 크롭 | 작음 |
| `encode_s` | DINOv3 + FLUX.2 VAE 인코딩 | 작음 |
| `denoise_s` | DiT 50스텝 × CFG 2배 = 100회 순전파 | **전체의 대부분** |
| `octree_s` | 옥트리 디코더: 앵커 8,192개 배치 | 작음 |
| `gaussians_s` | 가우시안 디코더: 앵커당 32개 → 262,144개 | 작음 |

- **워밍업 제외**: 첫 실행은 `torch.compile` 컴파일(1~3분)이 들어가므로 `harness.yaml: timing.warmup`(기본 1)회
  버리고 잰다.
- **여러 번 평균**: 이미지마다 계산량이 같으므로(토큰 길이 고정) 40장 = 시간 표본 40개다. 요약에는 **중앙값**
  (`total_s_median`, 튀는 값에 강함)과 평균·표준편차를 함께 남긴다. 한 이미지를 여러 번 재려면
  `timing.repeats`를 늘린다.
- 시간에는 파일 저장이 들어가지 않는다(저장은 측정 구간 밖).

### 메모리 — `peak_allocated_gib`, `peak_reserved_gib`

단계마다 `torch.cuda.reset_peak_memory_stats()` 후 최대치를 잰다. `allocated`는 텐서가 실제로 쓴 양(모델 가중치 포함),
`reserved`는 PyTorch가 드라이버에서 잡아 둔 양(작업 관리자에 보이는 값에 가깝다). 단계별 최대는 `<단계>_peak_gib`.
모델 크기는 `run_info.csv`의 `weights_gib`(전체 로드 후 증가량), `dit_mib`, `decoders_mib`, `encoders_mib`.

### 품질 — 생성이 끝나고 파이프라인을 내린 뒤 따로 계산

결과 .ply를 gsplat으로 렌더링해 비교한다. 카메라는 `configs/harness.yaml: render`에 고정:
물체 둘레 8방향(방위각 0, 45, …, 315°), 고도 20°, 거리 2.6, 시야각 40°, 512×512, 검은 배경.

| 열 | 비교 대상 | 뜻 |
|---|---|---|
| `lpips_ref` | 기준(원본) 설정의 같은 이미지 렌더 8장 | 사람 눈에 가까운 차이. 0 = 같음, 낮을수록 좋음 |
| `psnr_ref` | 〃 | 픽셀 오차(dB). 높을수록 좋음. 위치가 조금만 밀려도 크게 떨어져 3D 생성에는 거친 지표 |
| `clip_ref` | 〃 | CLIP ViT-L/14 임베딩 코사인 유사도. "같은 물체로 보이는가". 1 = 같음 |
| `iou_ref` | 〃 | 실루엣(알파 > 0.5) 겹침. 모양이 같은가 |
| `lpips_in`, `psnr_in`, `clip_in`, `iou_in` | 모델 입력 이미지 | 모델이 예측한 입력 카메라에서 렌더해 입력과 비교. 정면 일치도 |
| `clip_views_in` | 모델 입력 이미지 | 8방향 렌더와 입력의 CLIP 유사도 평균. 기준값 없이도 쓰는 점수 |

PSNR·LPIPS는 배경까지 포함한 화면 전체로 계산한다. 물체가 작거나 거의 비어 있으면 검은 배경끼리 일치해서 PSNR이
부풀려진다(배관 시험에서 거의 빈 렌더 두 장이 PSNR 34.6, IoU 0.08). 그래서 PSNR은 같은 이미지끼리 설정을 비교하는
상대값으로만 쓰고, 모양은 IoU, 생김새는 LPIPS·CLIP로 함께 판단한다.

`*_ref`는 "원본과 얼마나 같은가", `*_in`은 "입력 사진을 얼마나 잘 따르는가"다. 압축 모델이 원본과 달라도 입력을
잘 따르면 나쁜 결과가 아닐 수 있어 둘 다 본다.

**잡음 바닥(noise floor)** — 원본끼리도 시드가 바뀌면 결과가 달라진다(뒷면 등 사진에 안 보이는 부분).
`configs/baseline_seed43.yaml`(원본, 시드 43)을 재면 그 `lpips_ref`·`clip_ref`가 "원본이 원본 자신과 다른 정도"가
된다. 압축 설정의 차이가 이 범위 안이면 원본과 구별되지 않는다고 말할 수 있다.

**입력 카메라 규약 확인** — `*_in` 지표는 Idol이 예측한 카메라(yaw, pitch, radius, fov)를 렌더 카메라로 옮기는 규약에
달려 있다. 기준값을 잰 뒤 `scripts/check_camera.py`로 한 번 확인한다(규약이 맞으면 입력 실루엣과 IoU가 가장 높다).
2026-12-04 확인 결과 방향은 맞지만 물체가 약 0.67배 작게 렌더된다(물체마다 0.55 ~ 0.84). 12-10에 모델 자체의 특성으로
확인했다([idol-lite.md](idol-lite.md) 5번). 측정 하네스는 카메라를 보정하지 않으므로 `*_in` 4개는 결론에 쓰지 않고, 입력 충실도는 `clip_views_in`으로 본다([compression.md](compression.md)
"측정 조건과 한계").

## 결과 파일 — `results/`

| 파일 | 한 줄 = | 내용 |
|---|---|---|
| `csv/runs.csv` | 이미지 × 반복 1회 | 단계별 시간, 최대 메모리, 품질 지표(반복 0에만). 모든 통계의 원자료 |
| `csv/run_info.csv` | 평가 실행 1회 | GPU 상태(사용률, 온도, 클럭), 버전, 커밋, 모델 크기, 설정 전체(JSON) |
| `csv/summary.csv` | (설정, subset)별 최신 실행 | 중앙값·평균, 단계별 평균, DiT 비중, 최대 메모리, 품질 평균, 기준 대비 속도 배율 |
| `grids/<설정>.png` | — | 앞 6장: 입력, 입력 시점 렌더, 0/90/180/270° 렌더. 기준 행과 압축 행을 번갈아 |
| `outputs/<설정>/` | — | .ply, 모델 입력 이미지, 예측 카메라, 이미지별 시간 JSON (커밋하지 않음) |
| `csv/ab_dit.csv` | 설정 × 라운드 | `scripts/ab_dit.py`: DiT 평가 1회 시간을 설정끼리 번갈아 잰 값과 같은 라운드 안의 배율 |
| `csv/profile_<설정>.csv` | 부분 | `scripts/profile_dit.py`: DiT 평가 1회 중 어텐션·선형층·나머지 시간 |
| `csv/kernels.csv` | 연산 × 숫자 형식 | `scripts/bench_kernels.py`: DiT 블록 하나의 선형층·어텐션 처리량 |

**정밀도·양자화처럼 차이가 5~20%인 기법은 `evaluate.py` 실행끼리 비교하지 않는다.** 같은 DiT를 따로 실행한 측정이
최대 17% 흔들렸다(GPU가 전력 한도에 붙어 클럭이 오르내림). 이런 기법의 DiT 배율은 `scripts/ab_dit.py`로 재고,
`evaluate.py`는 끝까지 도는지, 단계별 시간, 메모리, 품질을 맡는다. 스텝 수처럼 배율이 큰 기법은 `evaluate.py`로 충분하다.

```powershell
.\.venv\Scripts\python.exe scripts\ab_dit.py configs\baseline.yaml configs\int8.yaml configs\prec_bf16.yaml
```

`summary.csv`의 `speedup_vs_ref` = 기준 중앙값 ÷ 이 설정 중앙값, `denoise_speedup_vs_ref` = DiT 구간만의 배율,
`denoise_share` = 전체 시간 중 DiT 비중. 같은 subset끼리만 비교한다.

## 바꿔 볼 곳

- `configs/harness.yaml: timing.repeats` — 1이면 이미지 40장이 표본 40개. 짧은 실험을 `--subset quick`으로 할 때
  3으로 올리면 표본이 24개가 되어 중앙값이 안정된다.
- `configs/harness.yaml: render.elevation`, `azimuths` — 위에서 내려다보는 시점(예: 고도 45°)을 넣으면 윗면 품질이,
  방위각을 촘촘히 하면 뒷면 품질이 지표에 더 많이 반영된다. 바꾸면 기준값도 다시 재야 한다(품질만:
  `--skip-generate`).
