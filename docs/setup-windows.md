# Windows + Blackwell 설치 기록 (1-1)

기준 PC: Windows 10, RTX 5060 Ti 16GB (sm_120), 드라이버 596.49, RAM 32GB. 2026-12-03 확인.

## 확정 버전

| 항목 | 버전 | 이유 |
|---|---|---|
| Python | 3.12.10 (`.venv`) | PyTorch, triton-windows 모두 지원 |
| PyTorch | 2.11.0+cu128 | cu128 계열 최신. Blackwell(sm_120) 커널 포함 |
| triton-windows | 3.6.0.post26 | torch 2.11과 짝 (`torch.compile` 동작에 필요) |
| CUDA 컴파일러 | nvcc 12.8.93 (NVIDIA 공식 redist zip, `.cache/cuda-12.8`) | 관리자 설치 없이 gsplat 빌드용. torch의 CUDA 12.8과 일치 |
| MSVC | VS Build Tools 2022, 14.44 | 이미 설치되어 있던 것 |
| gsplat | 1.5.3 (소스 빌드, `TORCH_CUDA_ARCH_LIST=12.0`) | 평가용 가우시안 렌더러 |
| transformers / diffusers | 5.25.1 / 0.43.0 | idol-sdk 의존성 |

## 설치 순서

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install torch==2.11.0+cu128 torchvision --index-url https://download.pytorch.org/whl/cu128
.\.venv\Scripts\python.exe -m pip install "triton-windows<3.7" ninja wheel
.\.venv\Scripts\python.exe -m pip install -e third_party\idol-sdk
```

gsplat은 `scripts/build_gsplat.py`가 아래 과정을 자동으로 한다 (CUDA 12.8 redist 받기 → 파이썬 헤더 영문 경로 복사
→ gsplat 소스 받기 → VS 2022 환경에서 빌드). 끝나면 `scripts/check_env.py`로 전체 점검.

```powershell
.\.venv\Scripts\python.exe scripts\build_gsplat.py
.\.venv\Scripts\python.exe scripts\check_env.py
```

수동으로 할 때의 cmd 설정 (스크립트가 하는 일과 같음):

```bat
set VSLANG=1033
set TORCH_DONT_CHECK_COMPILER_ABI=1
call "C:\Program Files (x86)\Microsoft Visual Studio\2022\BuildTools\VC\Auxiliary\Build\vcvars64.bat"
set CUDA_HOME=D:\p\idol-compress\.cache\cuda-12.8
set PATH=%CUDA_HOME%\bin;%PATH%
set TORCH_CUDA_ARCH_LIST=12.0
set DISTUTILS_USE_SDK=1
set INCLUDE=%INCLUDE%;D:\p\idol-compress\.cache\py312\include
set LIB=%LIB%;D:\p\idol-compress\.cache\py312\libs
set TMP=D:\p\idol-compress\.cache\tmp& set TEMP=D:\p\idol-compress\.cache\tmp
.venv\Scripts\python.exe -m pip install --no-build-isolation .cache\src\gsplat-1.5.3
```

CUDA 12.8 redist는 `https://developer.download.nvidia.com/compute/cuda/redist/redistrib_12.8.1.json`에 적힌
`cuda_nvcc`, `cuda_cudart`, `cuda_cccl`, `cuda_profiler_api` 네 개의 windows-x86_64 zip을 받아 SHA256을 확인하고
한 폴더(`.cache/cuda-12.8`)에 합쳤다. pip의 `nvidia-cuda-nvcc-cu12` 휠은 Windows판에 `nvcc.exe`와 `cudart.lib`가
없어서 빌드에 쓸 수 없다.

## 한글 사용자 이름(예: `C:\Users\홍길동`) 때문에 생긴 문제 3가지

| 증상 | 원인 | 해결 |
|---|---|---|
| `torch.compile` 첫 호출에서 `UnicodeDecodeError` (triton `knobs.py`) | inductor가 캐시 경로(`%TEMP%\torchinductor_홍길동`)를 환경 변수로 넘기고, triton C++ 코드가 그 값을 UTF-8로 읽다 실패 | `TORCHINDUCTOR_CACHE_DIR`, `TRITON_CACHE_DIR`, `TRITON_HOME`을 영문 경로로 지정 |
| gsplat 빌드 시 `'cp1' codec can't decode` | 한국어 MSVC가 버전 문구를 CP949로 출력, PyTorch가 이를 해석하다 실패 (영어 언어 팩이 없어 `VSLANG=1033`만으로는 안 됨) | `TORCH_DONT_CHECK_COMPILER_ABI=1` |
| gsplat 빌드 시 `Python.h: No such file` | 파이썬 설치 경로에 한글이 있어 컴파일러 인자로 넘어가며 깨짐 | 파이썬 `include`, `libs`를 영문 경로에 복사하고 `INCLUDE`, `LIB`에 추가 |

팀원 PC 사용자 이름이 영문이면 위 문제는 생기지 않는다.

### `torch.compile` 오류 다시 일으켜 보기 (2026-12-03)

`idol_compress`를 불러오지 않는 작은 스크립트로 sin·cos 식 하나를 `torch.compile`했다
(`TORCHINDUCTOR_CACHE_DIR`, `TRITON_CACHE_DIR`, `TRITON_HOME` 모두 없음, `TEMP=D:\Temp`).

| 캐시 경로 | 결과 |
|---|---|
| 기본값 (inductor 캐시 `D:\Temp\torchinductor_홍길동`, triton 캐시 `C:\Users\홍길동\.triton`) | **실패**, 9.5초. `UnicodeDecodeError: 'utf-8' codec can't decode byte 0x.. in position 22` |
| 영문 경로 (`idol_compress/env.py`가 하는 설정과 같음) | 성공 |

- 실패 위치: Triton이 커널 캐시 폴더를 정하려고 환경 변수를 읽는 곳(`triton/knobs.py` `getenv` ←
  `triton/runtime/cache.py`). 경로 22번째 바이트는 사용자 이름 첫 글자의 CP949 인코딩 첫 바이트다(값은 이름마다 다르다). 한글 경로가
  CP949 바이트로 전달됐는데 Triton이 UTF-8로 읽다가 깨진다.
- 처음 시도에서는 같은 기본 경로로 3분쯤 걸린 뒤 `RuntimeError: Cannot find ptxas.exe`로 실패했다. 같은 조건에서
  다시 돌리니 위의 UnicodeDecodeError가 났다. 어느 쪽이든 원인은 한글 경로이고, 영문 경로에서는 둘 다 나지 않는다.
- `idol_compress`의 모든 스크립트는 맨 처음에 `env.configure()`로 세 경로를 저장소 안 `.cache/`로 돌린다. SDK를
  직접 쓸 때(`python -m idol.sample` 등)는 PowerShell에서 먼저 지정한다.

```powershell
$env:TORCHINDUCTOR_CACHE_DIR = "D:\p\idol-compress\.cache\inductor"
$env:TRITON_CACHE_DIR = "D:\p\idol-compress\.cache\triton"
$env:TRITON_HOME = "D:\p\idol-compress\.cache"
```

## Hugging Face 접근

- `speridlabs/idol` (Idol 가중치 약 2.9GB): 제한 없음
- `facebook/dinov3-vith16plus-pretrain-lvd1689m`: **수동 승인** 필요. 이 프로젝트는 같은 가중치를
  Meta 공식 배포판으로 받아 변환해 쓴다 (아래 "DINOv3 Meta 배포판 변환")
- `black-forest-labs/FLUX.2-dev`: 승인 필요하지만 쓰지 않는다. 같은 VAE가 들어 있는 `black-forest-labs/FLUX.2-klein-4B`
  (Apache-2.0, 제한 없음)의 `vae/`만 받아 `image_encoders={'flux2_vae': 'black-forest-labs/FLUX.2-klein-4B'}`로 넘긴다
  (idol-sdk README가 허용하는 방식)

## DINOv3 Meta 배포판 변환 (2026-12-04)

Idol은 DINOv3를 transformers `AutoModel`로 Hugging Face 저장소에서 불러온다. 이 SDK는 저장소 id 대신 로컬 폴더도
받으므로, Meta가 직접 배포하는 같은 가중치를 transformers 형식 폴더로 바꿔 두면 원본 코드 경로 그대로 쓸 수 있다.

1. **신청**: https://ai.meta.com/resources/models-and-libraries/dinov3-downloads/ 에 이름, 생년월일, 이메일,
   국가, 소속을 적고 DINOv3 License에 동의한다. 양식은 **약어와 특수문자 없이** 정식 이름과 소속을 쓰라고 하고,
   어기면 승인이 안 될 수 있다고 적혀 있다(예: 소속은 `SSAFY (…)`가 아니라 `Samsung Software Academy For Youth`).
   사유 칸은 없다. 승인되면 메일로 다운로드 링크가 온다.
2. **받기**: 메일의 링크에서 ViT-H+/16 하나만 받는다. 파일 이름은
   `dinov3_vith16plus_pretrain_lvd1689m-7c1da9a5.pth`(fp32, 약 3.1 GiB)이고, 끝의 `7c1da9a5`는 파일 SHA256의 앞 8자리다.
3. **Meta 코드 받기** (변환 결과를 Meta 모델과 비교하는 데 쓴다. 2026-12-04 기준 커밋 `6876159`):
   ```powershell
   git clone https://github.com/facebookresearch/dinov3 .cache\src\dinov3
   ```
4. **변환**: 받은 파일의 해시를 확인하고, 변환한 뒤, Meta 모델과 출력을 비교한다(약 3분).
   ```powershell
   .\.venv\Scripts\python.exe scripts\convert_dinov3.py D:\경로\dinov3_vith16plus_pretrain_lvd1689m-7c1da9a5.pth
   ```
   결과는 `.cache/dinov3-vith16plus`(config.json, model.safetensors 3.1 GiB, conversion.json = 원본 파일 이름과
   SHA256)이고, `configs/baseline.yaml`의 `encoders.dinov3`가 이 폴더를 가리킨다. `scripts/check_env.py`가 폴더와
   출처를 확인한다.

변환은 값을 계산하지 않고 **이름만 바꾸거나 나눈다** (`src/idol_compress/dinov3_meta.py`). 규칙은 transformers가
Hugging Face 저장소를 만들 때 쓴 변환기(`convert_dinov3_vit_to_hf.py`)와 같다.

| Meta 코드 | transformers | 내용 |
|---|---|---|
| `blocks.N.attn.qkv` [3840, 1280] | `q_proj`, `k_proj`, `v_proj` | 세 행렬을 하나로 붙여 둔 것을 나눔 |
| `qkv.bias` × `bias_mask` | q, v 바이어스만 | Meta는 바이어스에 마스크를 곱해 쓰고, transformers에는 키 바이어스가 없다. 실제로 쓰이는 값(바이어스 × 마스크)을 옮기고, 키 부분이 0인지 확인한다. **배포 파일은 바이어스와 마스크가 전부 0**이다 |
| `blocks.N.mlp.w1, w2, w3` | `gate_proj`, `up_proj`, `down_proj` | SwiGLU: silu(w1·x) × (w2·x) → w3 |
| `storage_tokens` | `register_tokens` | 레지스터 토큰 4개 |
| `rope_embed.periods` | (저장 안 함) | transformers가 `rope_theta=100`에서 fp32로 계산. **배포 파일에는 bf16으로 반올림돼** 있다(예: 100^(1/16) = 1.3335 → 1.3359, 최대 상대 차이 1.9e-3). 반올림 범위를 넘으면 설정이 다른 것으로 보고 멈춘다 |

RoPE 주기 차이 때문에 "배포 파일을 그대로 불러온 Meta 모델"과 "Hugging Face 모델"은 처음부터 조금 다르다.
Idol은 Hugging Face 모델로 학습됐으므로 우리 폴더도 Hugging Face 모델과 같게(주기를 fp32로 계산) 만든다.
변환이 맞는지는 Meta 모델의 주기도 Meta 코드 자신의 fp32 공식으로 다시 계산한 뒤 비교해서 확인한다.

실제 가중치 결과 (2026-12-04, 1024×1024 예제 이미지, fp32):

| 비교 | 최대 차이 | 평균 차이 |
|---|---|---|
| 변환 폴더(SDK와 같은 `AutoModel.from_pretrained`) vs Meta 모델 (둘 다 fp32 주기) | 2.2e-5 | 1.3e-7 (토큰 RMS 0.19) → 같음 |
| 참고: 변환 폴더 vs 파일의 bf16 주기를 그대로 쓴 Meta 모델 | 2.8e-2 | 1.1e-4 |

SHA256 `7c1da9a54b3bdb33…`(파일 이름의 `7c1da9a5`와 일치), 파라미터 840,592,640개. 받은 원본은
`.cache/downloads/dinov3/`에 둔다.

확인한 것 (실제 가중치가 오기 전, 임의 가중치로):

| 시험 | 결과 |
|---|---|
| `--selftest`: Meta 모델에 임의 가중치(모든 값 흔듦), 직사각형 입력 256×384 | 최대 차이 4.9e-5 (토큰 크기 RMS 1.0) → 같음 |
| 일부러 틀린 변환: 5번 블록 gate/up 바꿈, q/k 바꿈, 레지스터 순서 뒤집음, RoPE 주파수 1% 틀림 | 1.6, 3.6e-2, 3.3e-1, 7.4e-3 → 모두 "다름" (허용치 1e-3) |
| 실제와 같은 경로: 임의 가중치 .pth → 변환 → `AutoModel.from_pretrained(폴더)` → Meta 모델과 비교, 1024×1024 | 토큰 [1, 4101, 1280], 최대 차이 2.0e-5 |
| 우리 로더로 Idol 전체 불러오기 (bf16) | DINOv3 840.6M, feature1 [1, 4101, 1280] |
| 파일 이름의 해시와 실제 SHA256이 다를 때 | 변환 전에 "download is damaged"로 멈춤 |

라이선스: 결과를 발표할 때 DINOv3를 썼다고 밝힌다. 가중치나 변환 폴더를 남에게 줄 때는 DINOv3 License 사본을
함께 줘야 하므로, 팀원은 같은 양식으로 직접 신청하는 편이 간단하다. `.cache/`는 git에 올라가지 않는다.

## 동작 확인 결과

- `torch.cuda.get_arch_list()`에 `sm_120` 포함, FP16 행렬곱 정상
- `torch.compile`(triton) 정상. 어텐션: cuDNN 커널 정상, FlashAttention 커널은 Windows용 PyTorch에 없음,
  memory-efficient 커널 정상. Idol은 최적화 모드에서 cuDNN 어텐션을 쓰므로 영향 없음
- gsplat 렌더링 정상 (테스트 구 2만 개, 512x512 4장 2ms)
- Idol: BiRefNet 배경 제거, DiT 50스텝(torch.compile), 옥트리·가우시안 디코더, `.ply` 저장까지 동작
  (DINOv3 승인 전이라 이미지 특징은 임의 값으로 대체한 시험)
- `torch.profiler`는 이 PC에서 GPU 쪽을 못 본다(`CUPTI_ERROR_INVALID_DEVICE`, CPU 쪽만 기록됨). 그래서 DiT 시간
  분해는 프로파일러 대신 `scripts/profile_dit.py`가 부분을 하나씩 빼고 잰 차이로 구한다

## optimize 켬/끔 비교 (`--no_optimize`, 2026-12-03)

SDK의 `--no_optimize`는 `IdolPipeline(optimize=False)`이고, 우리 설정으로는 `configs/no_optimize.yaml`
(`runtime.optimize: false`)이다. optimize가 켜는 것은 DiT의 `torch.compile`(트랜스포머 블록과 RePo 층),
CFG 두 갈래를 배치 2로 한 번에, TF32 행렬곱, cuDNN 어텐션 네 가지다. 끄면 컴파일이 없으니 Triton·한글 경로 문제와도
무관하다. DINOv3 승인 전이라 임시 인코더로 같은 이미지 3장(quick 앞 3장)을 생성했다.

| | optimize 켬 (원본 기본) | 끔 |
|---|---|---|
| 끝까지 생성 (.ply 저장) | 됨 | 됨 |
| 첫 실행 (워밍업 1장) | 120 s (컴파일 약 1분 포함) | 127 s (컴파일 없음, 생성 자체가 느림) |
| DiT 50스텝 (이미지 3장 평균) | 62.5 s | 119.1 s |
| DiT 평가 1회 (`ab_dit.py`, 번갈아 측정) | 1.305 s | 2.335 s (**1.79배 느림**) |
| DiT 구간 최대 메모리 | 2.48 GiB | 2.30 GiB (배치 1을 두 번) |
| 전체 최대 메모리 | 3.45 GiB | 3.45 GiB (최대치는 인코딩 구간) |

결과물은 같은 시드여도 비트 단위로 같지 않다(TF32 유무, 어텐션 커널, 연산 순서가 다름). 임시 인코더로는 원본도
물체 형태가 나오지 않아 이 차이가 품질에 주는 영향은 판단할 수 없다. 승인 후 실제 모델로 다시 비교한다.
