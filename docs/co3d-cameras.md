# CO3D 카메라와 경량 Idol 카메라

팀원이 CO3D 사진으로 복원한 장면에 경량 Idol이 만든 물체를 겹치려면 두 카메라의 규약을 맞춰야 한다.

- **규약이 다르다. 변환이 필요하다.** 변환은 `src/idol_compress/co3d.py`의 `opencv_camera()`가 한다.
- **변환해도 크기(거리)는 정해지지 않는다.** CO3D의 단위는 영상마다 다르고, 사진 한 장으로는 물체까지의 거리를 알 수 없다.
  거리 하나를 복원 결과에서 얻어 넣으면 `place_object()`가 물체의 자리를 계산한다.

## 무엇이 다른가

| | CO3D (`frame_annotations.jgz`의 `viewpoint`) | 경량 Idol (`<이름>_camera.json`) |
|---|---|---|
| 카메라 축 | PyTorch3D: x **왼쪽**, y **위**, z 앞 | OpenCV: x 오른쪽, y 아래, z 앞 |
| 곱하는 순서 | 행벡터: `X_cam = X_world @ R + T` | 열벡터: `X_cam = w2c @ X_world` |
| 초점거리와 중심점 | 정규화 단위. `ndc_isotropic`이면 짧은 변이 [-1, 1] | 픽셀 |
| 기준 사진 | 원본 프레임 전체 | 물체 둘레를 자른 1024×1024 |
| 카메라가 보는 곳 | 자유(물체가 화면 가장자리에 있을 수 있음) | 항상 물체 중심 |
| 원점 | 영상마다 다름 | 물체 중심 |
| 크기 단위 | 영상마다 따로 정규화. 미터가 아니고 영상끼리 비교할 수 없음 | 물체가 한 변 1인 정육면체 안에 들어감. 미터가 아님 |
| 위쪽 | 공식 문서에서 찾지 못함. 정해져 있다고 가정하지 않는다 | `.ply`는 −y |
| 사진 크기 순서 | `image.size` = (높이, 너비) | `crop.source_size` = (너비, 높이) |

CO3D의 크기 단위는 CO3D 논문 저자가 이슈에서 답한 내용이다. 장면마다 따로 정규화했고 "아마" 점구름의 표준편차를 1로 맞췄다고
했다. 촬영에 깊이 센서를 쓰지 않아 실제 길이는 알 수 없다.

## 변환

```python
import gzip, json
from idol_compress.co3d import opencv_camera

frames = json.load(gzip.open("<물체 종류>/frame_annotations.jgz", "rt", encoding="utf-8"))
frame = next(f for f in frames if f["image"]["path"].endswith("<영상 이름>/images/frame000001.jpg"))
w2c, K = opencv_camera(frame["viewpoint"], frame["image"]["size"])
```

하는 일은 세 가지다.

- 회전과 이동: `w2c[:3, :3] = F @ R.T`, `w2c[:3, 3] = F @ T`, `F = diag(-1, -1, 1)`. x와 y를 뒤집고 행렬을 전치한다.
- 초점거리: `fx = focal_length[0] * min(너비, 높이) / 2` (`ndc_isotropic`)
- 중심점: `cx = 너비 / 2 − principal_point[0] * min(너비, 높이) / 2`. 부호가 **빼기**다(x가 왼쪽을 보므로).

첫 번째 CO3D의 `ndc_norm_image_bounds`는 가로와 세로를 각각 너비 / 2, 높이 / 2로 곱한다. 함수가 `intrinsics_format`을 보고 알아서
고른다. 사진을 줄여서 쓰면 `K`의 앞 두 줄에도 같은 비율을 곱한다.

## 물체를 CO3D 장면에 놓기

```python
from idol_compress.co3d import place_object
M = place_object(camera, w2c, K, distance)   # X_co3d = M @ X_ply  (배율 하나 + 회전 + 이동)
```

- `camera`는 **같은 프레임**으로 만든 `<이름>_camera.json`의 내용이다. `fit.reliable`이 `true`인 것을 쓴다.
- `distance`는 카메라에서 물체 중심까지의 거리(CO3D 단위)다. 두 배 크고 두 배 먼 물체는 사진에서 똑같이 보이므로 사진
  한 장으로는 정할 수 없다. 얻는 방법은 두 가지다.
  - 팀원의 복원이나 CO3D `pointcloud.ply`에서 물체 부분의 중심을 구해 카메라 위치와의 거리를 잰다. 찍힌 쪽 표면만 있으면
    중심이 카메라 쪽으로 치우치니 주의한다.
  - 다른 프레임의 마스크와 가장 잘 겹치는 거리를 찾는다. 값 하나만 찾으면 된다. **아직 만들지 않았다.**
- **시선 각도 보정이 들어 있다.** 경량 Idol의 카메라는 물체를 정면으로 보지만 CO3D 카메라는 보통 물체 옆을 본다. 그 각도만큼
  물체를 돌려야 한다. `w2c`끼리 곧바로 이으면 이 각도만큼 물체가 틀어진다.

## 검사 결과 (2026-12-10, `scripts/check_co3d_cameras.py`)

CO3D 데이터 없이, 정답을 아는 가짜 프레임으로 확인했다.

```powershell
.\.venv\Scripts\python.exe scripts\check_co3d_cameras.py
```

1. **변환**: PyTorch3D 문서의 규칙대로 투영한 점과 변환한 행렬로 투영한 점이 같은 픽셀에 온다(카메라 200개, 최대 차이
   10⁻¹² 픽셀).
2. **놓기**: 원본 Idol 물체 8개를 무작위 크기·방향·위치로 가짜 장면에 놓고 세로 사진을 찍었다(16장, 물체가 화면 중심에서 2 ~ 12도
   벗어남). 사진을 자르고 카메라를 맞춘 뒤 물체의 자리를 되찾게 했다. 거리는 정답을 줬다.

| 중앙값 | 회전 오차 | 크기 오차 | 중심 오차(물체 크기 대비) | 찍은 시점 IoU | 60도 옆 시점 IoU |
|---|---|---|---|---|---|
| `place_object()` | 1.5도 (최대 7.8도) | 0.4% | 0.3% | 0.962 | **0.957** |
| 시선 각도 보정을 뺐을 때 | 4.1도 (최대 10.2도) | 0.4% | 0.3% | 0.932 | 0.899 |

**이 검사가 말해 주지 않는 것**

- 실제 CO3D 파일로는 아직 해 보지 않았다.
- 검사에서는 사진 속 물체와 3D가 같다. 실제로는 Idol이 만든 물체가 사진과 조금 다르고, 특히 안 찍힌 쪽은 모델의 추측이다.
- 카메라가 옆으로 기울어진(roll) 사진은 다루지 않는다. 카메라 맞추기(`camera_fit.py`)가 기울지 않은 카메라만 찾는다. 세로로
  들고 찍은 보통 사진은 괜찮지만, 많이 기울여 찍은 프레임은 피한다.

## 출처

- CO3D 필드 정의: [co3d/dataset/data_types.py](https://github.com/facebookresearch/co3d/blob/main/co3d/dataset/data_types.py)
- PyTorch3D 카메라 축과 정규화 단위: [pytorch3d.org/docs/cameras](https://pytorch3d.org/docs/cameras)
- OpenCV 변환식: [pytorch3d/renderer/camera_conversions.py](https://github.com/facebookresearch/pytorch3d/blob/main/pytorch3d/renderer/camera_conversions.py).
  CO3D 쪽에서도 이 코드를 쓰라고 안내한다([이슈 94](https://github.com/facebookresearch/co3d/issues/94)).
- CO3D의 크기 단위: [이슈 85](https://github.com/facebookresearch/co3d/issues/85)
