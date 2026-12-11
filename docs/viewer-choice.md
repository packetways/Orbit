# 웹 3D 뷰어 라이브러리 고르기 (지시 10의 2번, 코드 전 비교)

휴대폰 브라우저에서 경량 Idol 결과(.ply)를 열고, 손가락으로 돌리고 확대하고, 두 결과를 나란히 보는 뷰어를
`frontend/viewer/`에 순수 JS 모듈로 만든다. 그 전에 쓸 라이브러리를 고른다.

**결정 (12/11): Spark.** 아래 추천대로 정했고, 뷰어는 [frontend/viewer/](../frontend/viewer/README.md)에 있다.

## 웹에서 가우시안을 그리는 방식

가우시안 하나는 위치, 크기, 회전, 색, 불투명도를 가진 흐릿한 타원 덩어리다. 브라우저는 카메라가 움직일 때마다 덩어리를
화면의 2D 타원으로 옮기고, 작은 사각형 위에 가장자리가 흐려지는 타원을 그린 뒤 겹쳐 칠한다. 반투명한 것을 겹쳐 칠할 때는
순서가 맞아야 하므로, 시점이 바뀔 때마다 모든 덩어리를 카메라와의 거리순으로 다시 정렬한다. 휴대폰에서 느려지는 곳은 대개 이
정렬이다. 우리 결과는 가우시안 131,072개로, 수백만 개짜리 장면보다 훨씬 작다.

## 우리 .ply의 모양

표준 3DGS PLY다(위치, 법선, `f_dc_0~2` 색, 불투명도, 크기 3개, 회전 4개). 방향별 색 계수(SH)는 없다. 그래서 아래
라이브러리는 모두 그대로 읽을 수 있다. 가우시안 131,072개면 8.5 MiB이고, 전용 압축 형식으로는 4~5배 줄 것으로 추정한다
(README "파일 크기", 재지 않음).

## 후보 비교

조사일 2026-12-11. 크기는 CDN의 축소판(min) 파일을 gzip으로 압축해 잰 값이다. 휴대폰이 처음 한 번 받는 양이고, 그 뒤에는
브라우저가 캐시한다.

| | **Spark** | **PlayCanvas Engine** | Babylon.js | GaussianSplats3D | gsplat.js |
|---|---|---|---|---|---|
| 만든 곳 | World Labs와 공개 커뮤니티 | PlayCanvas | Microsoft 팀 | 개인(mkkellogg) | Hugging Face |
| 라이선스 | MIT | MIT | Apache-2.0 | MIT | MIT |
| 판, 최근 활동 | 2.4.0, 12/08 커밋 | 2.24.4, 12/11 커밋 | 9.39.0, 12/11 커밋 | 0.4.7(2025-01), 2025-10 이후 멈춤 | 1.2.9(2025-07), 2026-09 커밋 |
| 기반 | three.js 위에 얹음 | 자체 엔진 | 자체 엔진 | three.js | 자체(작은 렌더러) |
| 받는 크기 (gzip) | 957 KiB + three.js 189 KiB ≈ **1.1 MiB** | 732 KiB (+ 웹 컴포넌트 40 KiB) | 1,922 KiB (전체판) | 64 KiB + three.js 189 KiB | **45 KiB** |
| .ply | 됨 | 됨 | 됨 | 됨 | 됨 |
| compressed.ply | 됨 | 됨 (압축된 채로 GPU에 올림) | 됨 | 안 됨으로 앎 | 안 됨 |
| .spz | 됨 | 목록에 없음 | 됨 | 확인 못 함 | 안 됨 |
| .sog | 됨 (SOG v3, 12/08 추가) | 됨 (만든 곳) | 됨 | 안 됨 | 안 됨 |
| 그리는 방식 | WebGL2 | WebGL2, WebGPU | WebGL2, WebGPU | WebGL2 | WebGL2 |
| 휴대폰 | "모든 기기에서 빠름"을 내세움. 정렬을 WASM으로 해서 Safari에서도 빠름. 알려진 iOS 문제는 큰 장면을 나눠 받는 `.rad` 스트리밍에서만 있음(우리는 안 씀). 안드로이드는 GPU에서 거리를 읽어 오는 지연이 크다는 개발자 언급이 있음 | 휴대폰 공개 서비스(SuperSplat)를 직접 운영. 휴대폰용 권장 설정(안티에일리어싱 끄기, 화소 비율 1)을 문서로 줌 | 크고 무거움 | 만든 사람이 Spark를 쓰라고 권함 | 작지만 기능이 적음 |
| 돌리기·확대 | three.js의 OrbitControls (터치 지원) | 공식 camera-controls 스크립트 (터치 지원) | ArcRotateCamera | 내장 | 내장 |
| 두 결과 나란히 | 캔버스 두 개 또는 화면 나누기 | 다중 뷰 예제 있음 | 됨 | 됨 | 캔버스 두 개 |
| 압축 변환 도구 | 자체 도구(.spz, .rad) | splat-transform (MIT, .ply → .sog, compressed.ply) | 없음 | 자체 도구(.ksplat) | 없음 |

three.js 자체에도 가우시안 기능이 들어오고 있다(r187의 `examples/jsm/objects/GaussianSplat.js`, WebGPU 렌더러용).
아직 초기라서 이번 후보에서는 뺐다.

## 추천: Spark

1. **형식을 가장 넓게 읽는다.** .ply, compressed.ply, .spz, .sog를 모두 읽는다. 그래서 다음에 서버가 어떤 압축 형식을
   내보낼지 정할 때 뷰어가 걸림돌이 되지 않는다. API 초안([api.md](api.md) 6절)의 `format` 값만 늘리면 된다.
2. **three.js 위에서 돈다.** 터치로 돌리고 확대하는 OrbitControls, 화면 나누기, 나중의 겹쳐 보기(복원 결과와 Idol 보완을 한
   장면에)를 three.js의 흔한 방법으로 만들 수 있다. 자료와 예제가 가장 많다.
3. **MIT이고 활발하다.** 이번 주에도 커밋이 있다. 알려진 iOS 문제는 우리가 쓰지 않는 `.rad` 스트리밍에만 있다.

**대가:** 받는 크기가 약 1.1 MiB로 후보 중 두 번째로 크다(PlayCanvas보다 약 0.4 MiB 많다). 처음 한 번만 받고, 3D 파일
(지금 8.5 MiB) 하나보다 작으므로 받아들일 만하다고 본다.

**2순위는 PlayCanvas다.** 크기가 더 작고, 휴대폰 서비스를 직접 운영해 휴대폰 최적화가 가장 많다. 압축 형식 .sog와 변환
도구도 같은 곳에서 만든다. 다만 엔진 전체를 쓰는 방식이라, 화면 구성을 엔진 방식으로 짜야 하고 .spz는 읽지 않는다. 구현한
Spark 뷰어가 휴대폰에서 끊기면 PlayCanvas로 바꾼다. 뷰어 모듈의 바깥 모양(함수 이름과 인자)을 라이브러리와 상관없게 만들어
두면 바꾸는 비용이 작다.

**뺀 것:** Babylon.js는 너무 크다(1.9 MiB). GaussianSplats3D는 만든 사람이 Spark를 권하고 개발이 멈췄다. gsplat.js는 가장
작지만 압축 형식을 읽지 못한다.

## 확인받은 뒤 할 일

- `frontend/viewer/`에 Spark를 쓰는 뷰어 모듈: .ply 열기, 손가락·마우스로 돌리기·확대, 두 결과 나란히 보기.
- 라이브러리는 npm 대신 파일로 같이 두거나 CDN에서 받을지 정한다. 시연장 와이파이가 인터넷에 막혀 있을 수 있어서, 파일로
  두는 쪽(약 3 MB, 압축 전)을 기본으로 생각한다.
- Idol이 .ply를 저장할 때 축을 PLY 뷰어용으로 돌려 둔다(`(x, y, z) → (x, −z, y)`). 뷰어에서 물체가 똑바로 서는지 먼저 본다.
- 확인: 경량 Idol 결과 몇 개를 정적 파일로 두고 PC 브라우저와 휴대폰 브라우저(같은 와이파이)에서 연다. 휴대폰에서 첫 표시까지
  걸린 시간과 끊김을 적는다.

## 출처

- Spark: https://sparkjs.dev, https://github.com/sparkjsdev/spark (이슈 #117 정렬 속도, #481·#519 iOS `.rad` 스트리밍)
- PlayCanvas: https://developer.playcanvas.com/user-manual/gaussian-splatting/, `<pc-gsplat>` 문서, SOG 발표 글
  (blog.playcanvas.com, 2025-09-17)
- Babylon.js: https://doc.babylonjs.com/features/featuresDeepDive/mesh/gaussianSplatting
- GaussianSplats3D: https://github.com/mkkellogg/GaussianSplats3D (README 첫머리의 Spark 권고)
- 크기와 판: npm 레지스트리, jsDelivr CDN 파일, GitHub 저장소 정보 (2026-12-11)
