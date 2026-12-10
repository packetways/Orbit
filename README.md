# idol-compress

Idol(사진 1장 → 3D 가우시안 스플래팅, [speridlabs/idol](https://huggingface.co/speridlabs/idol), Apache-2.0)의
디퓨전 연산량을 줄이고, 원본 대비 속도·메모리·품질 변화를 같은 측정 하네스로 수치화하는 프로젝트.
기준 측정 PC: Windows, RTX 5060 Ti 16GB, RAM 32GB. SSAFY 2인 팀, 2026-12-23 마감.

## 구조

```
configs/            실행 설정 (YAML). baseline.yaml = 원본 기본값, 나머지는 extends로 차이만 적는다.
                    train_prompts.yaml = 증류 학습 이미지 프롬프트
scripts/            실행 진입점 (evaluate, generate, ab_dit, profile_dit, bench_kernels, check_env,
                    check_wrapper, check_camera, build_gsplat, convert_dinov3,
                    (1-5 증류) make_train_images, make_trajectories, distill, check_distill)
src/idol_compress/  우리 코드: 설정 로딩, 원본을 감싸는 단계별 실행기, (1-3) 측정, (1-4) 압축 기법(compress/),
                    샘플러(samplers.py), DiT만 따로 재는 도구(ditbench.py), Meta판 DINOv3 변환(dinov3_meta.py),
                    (1-5) 스텝 증류(distill/)
results/            csv/ 측정 결과(커밋), grids/ 렌더 비교 그림(커밋), outputs/ .ply 등 생성물(커밋 안 함)
docs/               설치 기록, Idol 구조 노트, 학습 실행 방법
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
.\.venv\Scripts\python.exe scripts\build_gsplat.py      # 평가용 렌더러, 10~20분
git clone https://github.com/facebookresearch/dinov3 .cache\src\dinov3   # Meta 공식 코드 (변환 확인용)
.\.venv\Scripts\python.exe scripts\convert_dinov3.py <Meta에서 받은 dinov3_vith16plus_...pth>   # 아래 설명
.\.venv\Scripts\python.exe scripts\check_env.py         # 전부 OK인지 확인
.\.venv\Scripts\python.exe scripts\generate.py --config configs\baseline.yaml --image third_party\idol-sdk\demo\examples\nb-armchair.webp
```

DINOv3 가중치는 Meta 신청 양식(https://ai.meta.com/resources/models-and-libraries/dinov3-downloads/)으로 받아
`.cache/dinov3-vith16plus`로 변환한다. Hugging Face 저장소 접근이 승인된 계정이라면 변환 대신
`configs/baseline.yaml`의 `encoders.dinov3`를 `facebook/dinov3-vith16plus-pretrain-lvd1689m`로 바꾸고
`hf auth login`해도 된다 (같은 가중치).

설치 중 막히는 곳과 이유는 [docs/setup-windows.md](docs/setup-windows.md), Idol 구조와 압축 지점은
[docs/idol-architecture.md](docs/idol-architecture.md), 측정 방법과 결과 파일은
[docs/measurement.md](docs/measurement.md), 학습 없는 압축 결과는 [docs/compression.md](docs/compression.md),
스텝 증류 설계와 학습 실행 방법은 [docs/distillation.md](docs/distillation.md), 빌린 GPU(RunPod)에서 증류를 돌리는
방법은 [docs/setup-cloud.md](docs/setup-cloud.md).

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

우리 코드는 Apache-2.0이다([LICENSE](LICENSE), 출처는 [NOTICE](NOTICE)).

- 원본 모델과 추론 코드: [speridlabs/idol](https://huggingface.co/speridlabs/idol),
  [idol-sdk](https://github.com/speridlabs/idol-sdk) (Apache-2.0). 고치지 않고 서브모듈로 연결했다.
- **Built with DINOv3.** DINOv3 가중치는 이 저장소에 없다. 쓰는 사람이 Meta에 직접 신청해서 받는다(위 빠른 시작).
- 모델 가중치는 저장소에 넣지 않는다. `configs/int8_steps10.yaml` 같은 학습 없는 압축은 원본 가중치를 자동으로 받아
  실행할 때 압축한다. `configs/distill_*.yaml`은 증류로 학습한 학생 가중치가 따로 있어야 돌아간다.
