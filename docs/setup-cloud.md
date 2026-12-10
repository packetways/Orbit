# 클라우드 GPU로 증류 돌리기 (RunPod, 1-5)

남은 증류 작업(경로 약 1,053개 → K = 10 학습 → K = 5 학습)은 이 PC(RTX 5060 Ti)로 약 48시간 걸린다. 그래서 RTX 5090
한 대를 시간 단위로 빌려 서버에서 끝까지 돌리고, 학생 파일(0.74 GB)만 이 PC로 가져온다. **속도·품질 측정은 계속 이
PC에서 한다**([distillation.md](distillation.md)와 같다).

왜 RunPod RTX 5090인가 (2026-12-08 조사):

- 이 PC와 같은 Blackwell 세대(sm_120)라 같은 PyTorch 빌드(`2.11.0+cu128`)가 그대로 돈다.
- Community Cloud가 시간당 약 $0.69, 초 단위 과금이다. 켜 둔 동안에는 다른 사람에게 넘어가지 않는다(on-demand).
- 예상: 이 PC 대비 약 3.5배라서 전체 약 14시간, 약 $10. **추정이라 서버에서 먼저 잰다**(4단계).

**실제 결과 (2026-12-08 ~ 12-10)**: RTX 5090은 빈 서버를 잡지 못해 Community Cloud의 **RTX 5080(시간당 $0.41)**을 썼다. 경로 1개
27~28초, 학습 구간 1개 1.2초로 이 PC의 약 2.2배였다. 두 번째 학습은 경로 1,053개, K = 10(5,000번), K = 5(4,000번)까지
20시간 40분, 약 $8.5가 들었다. 학생 파일을 받아 해시를 확인한 뒤 12-10에 Terminate했다.

| 어디서 | 무엇을 |
|---|---|
| 이 PC | 업로드 묶음 만들기, 업로드, 진행 확인, 학생 파일 받기, 측정 |
| 서버 | 설치, 경로 만들기, K = 10 학습, K = 5 학습 |

필요한 파일: `scripts/cloud/`

| 파일 | 실행 위치 | 하는 일 |
|---|---|---|
| `pod.py` | 이 PC | 묶음 만들기(`pack`), 접속 정보 저장(`connect`), 업로드, 원격 명령, 결과 받기(`fetch`) |
| `setup.sh` | 서버 | GPU·드라이버 확인, Python 3.12 venv, 패키지, DINOv3 해시 확인, Hub 모델 받기(버전 고정) |
| `run.sh` | 서버 | `check`(속도 확인), `start`(전체를 백그라운드로), `status`(진행 상황) |
| `env.sh` | 서버 | 두 스크립트가 같이 쓰는 경로와 버전 |

## 1. 계정과 결제 (직접)

1. runpod.io에 가입한다.
2. **Billing**에서 충전한다. $20을 권장한다. 예상 비용 약 $10에 여유를 둔 값이다. 자동 충전이나 잔액 알림도 켠다.
   **잔액이 0이 되면 서버가 멈추고, 네트워크 볼륨이 없는 서버는 데이터가 지워질 수 있다**(RunPod 결제 문서).
3. 이 작업에만 쓸 SSH 키를 만든다(비밀번호 없이). `pod.py`가 이 이름의 키를 쓴다.

   ```powershell
   ssh-keygen -t ed25519 -f "$HOME\.ssh\runpod_idol_ed25519" -C idol-compress-runpod
   ```

   **Settings → SSH Public Keys**에 `runpod_idol_ed25519.pub`의 한 줄을 통째로 붙여 넣는다. 비밀 키(`.pub`이 없는 파일)는 이 PC
   밖으로 내보내지 않는다.

## 2. 서버 빌리기 (직접, 5분)

**Pods → Deploy**에서:

| 항목 | 값 | 이유 |
|---|---|---|
| 클라우드 | Community Cloud | Secure Cloud는 약 2배 값. 5090이 없거나 공인 IP가 계속 안 잡히면 Secure로 |
| GPU | RTX 5090 × 1 | 없으면 RTX 4090(약 $0.34/시간, 이 PC 대비 약 2.5배) |
| 필터 | Cloud type Community, **Public IP 켬** | 공인 IP가 있는 서버만 보인다(아래) |
| 템플릿 | Runpod PyTorch 2.8.0, **CUDA 12.8.1** 판 | SSH가 이미 설정돼 있다. 기본(CUDA 13.2) 판은 드라이버가 새 서버만 골라 재고가 더 적다. torch는 venv에 따로 깐다 |
| Container Disk | 50 GB | 템플릿 권장값. 이미지와 설치 캐시. 서버를 멈추면 지워진다 |
| Volume Disk | 80 GB | `/workspace`. 경로 40 GB + 학습 결과 12 GB + venv·모델 11 GB + 업로드 풀기 8 GB. 멈춰도 남고, 삭제(Terminate)하면 지워진다 |
| Encrypt volume | 보이면 체크 | DINOv3 개인 사본이 디스크에 암호화되어 저장된다 |
| 과금 | On-Demand | 중간에 회수되는(spot·interruptible) 방식은 쓰지 않는다 |

**공인 IP가 꼭 있어야 한다.** 파일 복사(SCP)는 RunPod의 기본 SSH 중계로는 안 된다. Community Cloud는 공인 IP가
보장되지 않으므로, 배포 후 **Connect** 탭에 **SSH over exposed TCP** 줄이 있는지 본다.

- 있으면 그 줄(`ssh root@<IP> -p <포트> -i ...` 꼴)을 복사해 전달한다.
- `...@ssh.runpod.io` 줄만 있으면 공인 IP가 없는 서버다. 그 서버는 바로 Terminate하고 다른 서버로 다시 띄운다.
  여기까지 몇 센트 든다.

## 3. 업로드와 설치 (15~20분)

```powershell
.\.venv\Scripts\python.exe scripts\cloud\pod.py pack       # .cache\cloud\upload.tar (3.9 GiB). 코드를 고쳤으면 다시
.\.venv\Scripts\python.exe scripts\cloud\pod.py connect "ssh root@<IP> -p <포트> -i ~/.ssh/id_ed25519"
.\.venv\Scripts\python.exe scripts\cloud\pod.py upload
.\.venv\Scripts\python.exe scripts\cloud\pod.py run "bash /workspace/idol-compress/scripts/cloud/setup.sh"
```

- `connect`는 붙여 넣은 줄에서 주소와 포트만 뽑아 `.cache/cloud/pod.json`에 저장한다. 키는 항상
  `runpod_idol_ed25519`를 쓰므로 줄 안의 `-i` 경로는 무시한다. 저장 뒤 서버의 GPU와 디스크를 출력한다.
- 묶음 내용
  - 코드: `configs`, `docs`, `scripts`, `src`, `third_party/idol-sdk`. `.git`, `.venv`, `__pycache__`는 뺀다.
  - 학습 이미지 999장과 `prompts.json`. `rejected/`는 뺀다.
  - DINOv3 변환본 3.1 GB와 그 해시(`cloud_manifest.json`).
- Idol(2.9 GB)과 FLUX.2 VAE는 묶음에 넣지 않는다. 둘 다 Hub에서 로그인 없이 받을 수 있어서(gated 아님) 서버가
  직접 받는다.
- `setup.sh` 순서
  1. 드라이버가 CUDA 12.8 이상인지 본다. 아니면 멈춘다.
  2. `uv`로 Python 3.12 venv를 `/workspace/venv`에 만들고 `torch 2.11.0+cu128`과 `requirements.txt`를 깐다.
  3. 업로드된 DINOv3를 해시로 확인한다.
  4. Idol과 FLUX.2 VAE를 받는다. 이 PC가 쓴 것과 같은 버전인지 커밋 해시로 확인한다:
     `speridlabs/idol@2731c229`, `FLUX.2-klein-4B@e7b7dc27`. Hub에 새 버전이 올라왔으면 멈춘다. 선생이 달라지면
     이 PC에서 잰 원본과 비교할 수 없기 때문이다.
  5. 마지막으로 오프라인 모드에서 DiT를 불러 본다.
- 다시 실행해도 된다. 끝난 단계는 건너뛴다.

## 4. 속도 확인 (약 10분) → 계속할지 정한다

```powershell
.\.venv\Scripts\python.exe scripts\cloud\pod.py run "bash /workspace/idol-compress/scripts/cloud/run.sh check"
```

학습 이미지 3장으로 경로 3개를 만들고(첫 번째는 `torch.compile` 준비 시간 포함), `check_distill.py`로 학습 한 스텝을 잰다.

| 항목 | 이 PC (RTX 5060 Ti) | 서버 |
|---|---|---|
| 경로 1개 (2·3번째 값) | 61 s | 잰 값 |
| 학습 한 스텝 (구간 1개) | 2.8 s | 잰 값 |

예상 시간은 이 PC의 시간을 속도 배율로 나눠 구한다.

- 경로 1,053개: 약 18시간 ÷ (61 s ÷ 서버 값)
- K = 10 학습: 5,000번 × 구간 4개 × 서버 값
- K = 5 학습: 4,000번 × 구간 4개 × 서버 값

시간당 값을 곱하면 비용이다. 여기서 잠깐 멈추고 계속할지 정한다. 이 3개 경로는 본 실행에서 다시 만들지 않는다.

## 5. 본 실행 (몇 시간, 서버 혼자)

```powershell
.\.venv\Scripts\python.exe scripts\cloud\pod.py run "bash /workspace/idol-compress/scripts/cloud/run.sh start"
.\.venv\Scripts\python.exe scripts\cloud\pod.py status      # 언제든: 진행, 마지막 로그, GPU, 디스크
```

`start`는 아래 세 단계를 순서대로 돌린다. 백그라운드(`nohup setsid`)라서 SSH가 끊겨도, 이 PC를 꺼도 계속 돈다.
로그는 `/workspace/logs/all.log`에 쌓인다.

1. 경로 만들기: [distillation.md](distillation.md)의 2)와 같다. 평가 세트 40장은 자동으로 빠진다.
2. K = 10 학습: `--iters 5000`. 시간 제한(`--hours`)은 두지 않는다.
3. K = 5 학습: `--init`으로 K = 10 학생에서 출발하고 `--iters 4000`이다.

멈췄다가 다시 `start`하면 이어서 한다.

- 이미 있는 경로 파일은 건너뛴다. 쓰다 만 파일은 `.part`로 남아 완성본으로 착각하지 않는다.
- 학습은 `train_state.pt`가 있으면 `--resume`한다. 500번마다 저장되므로 최대 500번어치를 다시 한다.
- 끝난 단계는 `/workspace/logs/*.done` 표시를 보고 건너뛴다.

이 PC에서 할 일:

- 경로가 다 만들어지면(`status`에서 K = 10이 시작되면) `pod.py wipe-dinov3`로 서버의 DINOv3 사본을 지운다. 학습에는
  필요 없다.
- K = 10이 끝나면 `pod.py fetch k10`으로 학생 파일을 받는다. 서버가 K = 5를 학습하는 동안 이 PC에서
  `evaluate.py --config configs\distill_k10.yaml`로 잰다. 측정 전에는 GPU를 쓰는 프로그램(게임, 음성 서버)을 끈다.
- K = 5가 끝나면 `pod.py fetch k5`로 받는다.

받는 파일은 `student.safetensors`, `student_best.safetensors`, `log.csv`, `val.csv`다. 합쳐서 약 1.5 GB이고
`.cache/distill/runs/k10/`(또는 `k5/`)에 저장된다. `train_state.pt`(4.5 GB)는 받지 않는다.

## 6. 정리 (꼭)

- **Terminate한다(Stop이 아니라).** 멈춰 둔(Stop) 서버도 디스크 요금이 실행 중의 2배(GB당 월 $0.20)로 계속 나간다.
  Terminate하면 `/workspace`(경로 40 GB, DINOv3, 학습 상태)가 모두 지워진다.
- 경로를 나중에 또 쓸 것 같으면, 지우기 전에 받아 두거나(40 GB) Stop 상태로 둔다. Stop 상태로 두면 100 GB 기준
  하루 약 $0.67이다.
- 남은 잔액은 계정에 그대로 남는다.
- 다 끝나면 RunPod 설정에서 공개 키를 지우고, 이 PC의 `~/.ssh/runpod_idol_ed25519*` 두 파일도 지워도 된다.

## 문제가 생기면

| 증상 | 원인과 해결 |
|---|---|
| Connect 탭에 `SSH over exposed TCP`가 없다 | 공인 IP가 없는 서버. Terminate하고 다시 띄우거나 Secure Cloud로 |
| `setup.sh`: `driver is older than CUDA 12.8` | 그 서버의 드라이버가 RTX 50 시리즈용 torch를 못 돌린다. 다른 서버로 |
| `setup.sh`: `HASH MISMATCH` | 업로드가 깨졌다. `pod.py upload`를 다시 |
| `setup.sh`: `the Hub has a newer version` | Idol이나 FLUX.2 VAE가 갱신됐다. 진행하지 말고 먼저 정한다(선생이 바뀐다) |
| 잔액이 떨어져 서버가 멈췄다 | 충전 → 서버 Start → `setup.sh` 다시(컨테이너 디스크가 지워져 `uv`를 다시 깐다) → `run.sh start` |
| SSH가 끊겼다 | 작업은 계속 돈다. 다시 접속해 `pod.py status` |
| 서버가 바뀌어 IP·포트가 달라졌다 | `pod.py connect`를 새 줄로 다시 |
