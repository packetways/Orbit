# 라이선스와 출처

공개한 것은 두 가지다. 이 저장소(코드, 측정값, 렌더 그림)와 Hugging Face의
[학생 모델](https://huggingface.co/yoon57296/idol-fewstep)(Idol의 DiT를 이어 학습한 가중치). 둘이 쓰거나 거쳐 온 것을 2026-12-11에 공식
문서에서 확인했다. 법률 검토를 받은 것은 아니다.

## 표

| 무엇 | 어디에 썼나 | 공개한 것에 들어 있나 | 라이선스 (출처) | 비상업 제한 | 지켜야 할 것 |
|---|---|---|---|---|---|
| Idol 가중치와 SDK | 전체의 바탕 | 학생 = 고친 DiT 가중치. SDK는 서브모듈 링크. `runner.py`와 `student.py`는 SDK 코드 일부를 옮겨 적음 | Apache-2.0 ([모델](https://huggingface.co/speridlabs/idol), [SDK](https://github.com/speridlabs/idol-sdk/blob/main/LICENSE)) | 없음 | 라이선스 사본, 고쳤다는 표시, 원래 저작권 표기 유지 |
| └ diffusers의 Wan 코드 | SDK `dit.py`의 바탕 | `student.py`의 `forward` | Apache-2.0 ([원본 파일](https://github.com/huggingface/diffusers/blob/main/src/diffusers/models/transformers/transformer_wan.py)) | 없음 | "The Wan Team and The HuggingFace Team" 저작권 표기 유지 |
| └ TripoSplat | Idol의 바탕이라고 SDK가 밝힘 | 확인 못 함 (아래) | MIT ([LICENSE](https://github.com/VAST-AI-Research/TripoSplat/blob/main/LICENSE)) | 없음 | 코드나 그 일부를 배포하면 저작권과 허가 문구 포함 |
| FLUX.2 VAE | 사진 인코더 | 아니요. 쓰는 사람이 내려받음 | Apache-2.0 ([공식 저장소의 "autoencoder"](https://github.com/black-forest-labs/flux2#flux2-autoencoder)) | 없음 | 배포하지 않으므로 출처만 적음 |
| FLUX.2 [klein] 4B | 학습 이미지 999장 생성 | 아니요. 모델도 이미지도 공개하지 않음 | Apache-2.0 ([모델 카드](https://huggingface.co/black-forest-labs/FLUX.2-klein-4B)) | 없음. **9B와 [dev]는 비상업**이라 쓰지 않음 | 배포하지 않으므로 출처만 적음 |
| DINOv3 ViT-H+/16 | 사진 인코더. 학습 경로를 만들 때도 사용 | 가중치는 아니요. 각자 Meta에 신청 | DINOv3 License ([전문](https://github.com/facebookresearch/dinov3/blob/main/LICENSE.md)) | 없음. 군사·무기 등 금지 용도 있음 | 발표할 때 DINOv3를 썼다고 밝힘(1.b.ii). 가중치나 파생물을 배포하면 같은 라이선스로, 사본과 함께(1.b.i) |
| transformers의 DINOv3 변환 코드 | `dinov3_meta.py`가 이름 대응을 따름 | 대응표 | Apache-2.0 ([원본 파일](https://github.com/huggingface/transformers/blob/main/src/transformers/models/dinov3_vit/convert_dinov3_vit_to_hf.py)) | 없음 | "The HuggingFace Team" 저작권 표기 유지 |
| CO3D 코드 | 카메라 규약을 확인하려고 읽음 | 아니요. `co3d.py`는 새로 쓴 변환 코드 | **CC BY-NC 4.0** ([README의 License](https://github.com/facebookresearch/co3d#license)) | **비상업만** | 코드를 복사해 넣지 않는다 |
| CO3D 데이터 | 아직 쓰지 않음 | 아니요 | **CC BY-NC 4.0** ([내려받기 페이지의 약관](https://ai.meta.com/datasets/co3d-downloads/)) | **비상업만** | 사진이나 그것으로 만든 그림을 공개하면 출처, 라이선스 링크, 바꿨다는 표시 |
| BiRefNet | 배경 지우기 | 아니요. Idol 저장소에서 내려받음 | MIT ([모델 카드](https://huggingface.co/ZhengPeng7/BiRefNet)) | 없음 | 배포하지 않으므로 출처만 적음 |
| Idol SDK 예제 이미지 | 평가 40장, 학습 54장 | `results/grids`의 그림 | Apache-2.0 (SDK 저장소에 포함) | 없음 | 출처 표기 |
| three.js 0.187.0, Spark 2.4.0 | 3D 뷰어 (`frontend/viewer`) | `frontend/vendor`에 같이 둠 | MIT ([three.js](https://github.com/mrdoob/three.js), [Spark](https://github.com/sparkjsdev/spark)) | 없음 | 각 폴더의 LICENSE 유지 |
| Vue 3.5.47 | 휴대폰 화면 (`frontend/app`), 빌드 없이 씀 | `frontend/vendor/vue`에 같이 둠 | MIT ([Vue](https://github.com/vuejs/core)) | 없음 | 폴더의 LICENSE 유지 |
| Draco 해독기 (three.js에 든 판) | GLB 메시 뷰어가 Draco GLB를 풂 | `frontend/vendor/three/addons/libs/draco/` | Apache-2.0 ([google/draco](https://github.com/google/draco)) | 없음 | 라이선스 사본. 저장소의 `LICENSE`가 같은 Apache-2.0 전문 |
| pymeshlab 2025.7 | 메시 면 줄이기 B (`gs_to_mesh.py`, 지시 11 비교용) | 아니요. 12/12에 `requirements.txt`에서 뺐다. B 비교를 다시 돌릴 때만 각자 설치 | **GPL-3.0** ([PyMeshLab](https://github.com/cnr-isti-vclab/PyMeshLab)) | 없음 | 설치돼 있을 때만 스크립트가 불러온다(`decimate_meshlab` 한 곳). GLB로 가는 기본 경로는 Open3D(C)다 |
| Open3D 0.20 | TSDF 비교, 메시 면 줄이기 C | 아니요. pip로 설치 | MIT ([Open3D](https://github.com/isl-org/Open3D)) | 없음 | 출처만 적음 |
| Sculta (npm `sculta-3d` 0.4.6) | 메시 면 줄이기 A (지시 11 시험) | 아니요. 저장소 밖에 설치해 따로 실행 | **GPL-3.0** (npm 패키지) | 없음 | 코드나 실행 파일을 저장소에 넣지 않는다 |
| trimesh, PyMCubes | 메시 읽기·쓰기, 마칭 큐브 | 아니요. pip로 설치 | MIT, BSD-3-Clause | 없음 | 출처만 적음 |
| liquid-glass-js | 유리 모양 시험(`?look=glass`)의 렌즈 | `frontend/app/glass.js`가 굴절 식과 색조를 고쳐 씀. 라이브러리 자체는 넣지 않음 | MIT ([liquid-glass-js](https://github.com/dashersw/liquid-glass-js)) | 없음 | 저작권과 허가 문구를 `glass.js` 머리에 둠 |
| apple-design, apple-liquid-glass 스킬 | 유리 모양 시험의 디자인 안내서 | 아니요. 글을 읽고 따랐을 뿐 코드나 글을 옮기지 않음 | MIT ([dickwu/apple-design-skill](https://github.com/dickwu/apple-design-skill), [naplesblue/apple-design-skill](https://github.com/naplesblue/apple-design-skill)) | 없음 | 출처만 적음. 애플 글꼴, SF Symbols, 애플 그림은 쓰지 않음 |
| gltf-transform 4.5.1 (Draco 인코더 포함) | GLB를 Draco로 줄임 | 아니요. 저장소 밖에 설치 | MIT ([gltf-transform](https://github.com/donmccurdy/glTF-Transform)), Draco는 Apache-2.0 | 없음 | 출처만 적음 |
| Google Scanned Objects 830개 | 닮은 물체 카탈로그 (`catalog/gso`, 지시 19) | 물체마다 사진 1장(256px로 줄임), 이름·종류·브랜드. 3D 파일은 없음. 출처 표 `catalog/gso/sources.csv` | **CC BY 4.0** ([Gazebo Fuel의 GoogleResearch](https://fuel.gazebosim.org/1.0/GoogleResearch/models), 물체마다 `metadata.pbtxt`에 적힘) | 없음 | 출처 표시(NOTICE, 화면의 출처는 `source.json`에). 라이선스는 `scripts/build_catalog.py`가 물체마다 확인 |

## 확인 못 한 것

- **학생 모델이 DINOv3의 파생물인가.** 학생에는 DINOv3 가중치가 없지만, DINOv3가 뽑은 특징을 입력으로 받아 학습했다. DINOv3 License에는
  "derivative works"의 정의가 없어 이런 모델이 들어가는지 글만으로는 알 수 없다. 원본 Idol도 DINOv3 특징을 입력으로 받고 Apache-2.0으로
  공개돼 있다. 파생물로 본다면 학생도 DINOv3 License로 배포해야 한다.
- **Idol 가중치가 TripoSplat 가중치에서 이어 학습한 것인가.** SDK에는 "builds on TripoSplat"이라고만 적혀 있다. 둘 다 상업 이용과
  재배포를 허용하므로 출처를 적어 둔다.
- **예제 이미지 하나하나의 출처.** SDK에 따로 적혀 있지 않다.
  `frontend/app/media/showcase/`(웹 앱의 첫 화면)에는 그 예제 이미지 다섯 장을 240px로 줄인 사본(`photo-*.jpg`)과,
  그 이미지로 만든 우리 3D 결과의 렌더가 있다. results/grids의 그림과 같은 처지다.

## 데모를 공개할 때

CO3D 사진이 보이는 그림, 영상, 복원 결과에는 CC BY-NC 4.0이 따라온다. 이 저장소의 Apache-2.0으로 덮을 수 없다. 저장소에 넣는다면
폴더를 나누고 그 폴더에 출처와 CC BY-NC 4.0을 적는다. 상업적으로는 쓸 수 없다.
