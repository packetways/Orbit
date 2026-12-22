# 3D 뷰어 (`frontend/viewer/`)

경량 Idol 결과(.ply)를 브라우저에서 여는 순수 JS 모듈이다. 라이브러리는 Spark 2.4.0 + three.js 0.187.0이다. 고른 이유는
[docs/viewer-choice.md](../../docs/viewer-choice.md)에 있다. 라이브러리 파일은 [`../vendor/`](../vendor/README.md)에 같이 두어
인터넷 없이도 돈다.

- `viewer.js`: 뷰어 모듈. 페이지나 Vue 컴포넌트가 이것만 부른다.
- `demo.html`: 시험 페이지. 예제 고르기, 파일 열기, 하나 보기와 나란히 보기, 자동 회전, 측정값 표시.
- `glb.html`: 메시 GLB 시험 페이지(지시 11). three.js의 GLTFLoader와 DRACOLoader로 연다. 예제는
  `python scripts/viewer_samples.py --mesh results/outputs/mesh128 --only-mesh`로 `samples/mesh/`에 복사한다.
  주소 뒤에 `?glb=<파일>&camera=<카메라 json>`을 붙이면 바로 연다.

## 해 보기

```
python scripts/viewer_samples.py          # results/outputs의 결과 몇 개를 frontend/samples/에 복사 (git에 안 올라감)
python scripts/serve_viewer.py            # http://localhost:8795/viewer/demo.html
python scripts/serve_viewer.py --lan      # 같은 와이파이의 휴대폰에서 열 주소도 출력
```

`--lan`을 처음 쓰면 Windows가 Python의 네트워크 접근을 허용할지 한 번 묻는다. 허용해야 휴대폰에서 열린다. 서버는
`frontend/` 아래 파일만 내준다. `python -m http.server` 대신 이 스크립트를 쓰는 이유는, Windows 레지스트리에 따라 `.js`가
`text/plain`으로 나가면 브라우저가 모듈을 실행하지 않기 때문이다.

주소 뒤에 `?a=<3D 파일>&ac=<카메라 json>&b=...&bc=...`을 붙이면 그 파일을 바로 연다. `b`가 있으면 나란히 본다.

## 모듈 쓰는 법

```js
import { createViewer, createCompare } from './viewer.js';

const viewer = createViewer(element, { onStats: s => console.log(s) });  // element는 크기가 있어야 한다
await viewer.load(result.model.url, { camera: result.camera.url });      // API 초안의 GET /jobs/{id} 결과
viewer.resetView();          // 처음 시점 (사진을 찍은 방향)
viewer.setAutoRotate(true);  // 저절로 천천히 돌기
await viewer.whenVisible();  // 마지막 load()의 물체가 처음 보인 프레임까지 기다리기
await viewer.load(url, { scene: { shadow: false, distance: 1.1, elevation: 10 } });  // 동영상으로 만든 장소(12/22): 그림자 없이
                             // 그 거리에서 시작한다. 그 절반까지 다가갈 수 있다. scene을 빼면 물체 하나를 보는 방식 그대로다
await viewer.turnOnce(3600); // 같은 높이·거리로 한 바퀴 돌고 시작한 자리에서 멈추기 (손으로 잡으면 그 자리에서 멈춤)
await viewer.objectBox();    // 다음 프레임에서 물체가 놓인 상자 { x, y, width, height } (CSS 픽셀, 캔버스 왼쪽 위 기준)
viewer.setBackground('#0b0c10');  // 물체 뒤 색 (CSS 색이면 된다). 화면이 밝은↔어두운으로 바뀔 때
viewer.dispose();            // 화면에서 뺄 때 꼭 부른다 (브라우저가 WebGL을 몇 개까지만 허용)

const compare = createCompare(element);  // 두 결과 나란히, 같이 돈다. 세로 화면에서는 위아래로 놓인다
await compare.left.load(a); await compare.right.load(b);
```

- `load`는 URL, `File`(파일 고르기), `{ bytes, name }`을 받는다. 확장자로 형식을 안다: `.ply`, `.spz`, `.sog`, `.splat`,
  `.ksplat`. 카메라는 URL, `File`, 객체, `null`을 받는다.
- 카메라 파일은 두 형식을 읽는다. 경량 Idol의 `idol-lite camera v1`(`ply.c2w`)과, 평가 결과의 Idol 원래 예측(`yaw`,
  `pitch`)이다. 카메라가 없으면 정면 위 15°에서 본다.
- Vue에서는 `onMounted`에서 `createViewer`, `onBeforeUnmount`에서 `dispose`를 부른다. 번들러를 쓰면 `vendor/` 대신 npm의
  `three@0.187.0`, `@sparkjsdev/spark@2.4.0`을 설치한다.
- 뒷배경은 `createViewer(element, { background })`로 처음에 정하고, 나중에는 `setBackground`로 바꾼다. 다시 불러오지 않는다.
- 바닥 그림자(12/13 예시): `createViewer(element, { shadow: true })` 또는 `viewer.setShadow(true)`. 물체 맨 아래에 둥글고
  옅은 그림자가 깔린다. 기본은 꺼짐. 물체를 찾는 프레임(`whenVisible`, `objectBox`)에서는 그림자를 빼고 그린다.
- 바깥 함수는 Spark를 드러내지 않는다. 휴대폰에서 끊겨 PlayCanvas로 바꾸게 되면 `viewer.js` 안만 바꾼다.

## 좌표

Idol 세계는 z가 위다. Idol은 .ply를 저장할 때 축을 바꾼다(`(x, y, z)_ply = (x, −z, y)_idol`). 그래서 파일에서는 −y가 위다.
three.js는 y가 위이므로, 뷰어는 물체를 x축으로 반 바퀴 돌려 놓는다. 평가 사진 몇 장을 열어 입력 사진과 같은 방향으로
똑바로 서는 것을 눈으로 확인했다.

## 측정값

화면 아래에 1초마다 나온다.

| 이름 | 뜻 |
|---|---|
| 받기 | 파일을 받는 데 걸린 시간 |
| 첫 화면 | 불러오기 시작부터 물체가 처음 그려진 프레임까지. 화면 가운데가 배경색과 달라지는 순간을 잰다 |
| fps | 1초 동안 그린 프레임 수. 화면 주사율(보통 60)이 상한이다 |
| 가장 긴 프레임 | 그 1초 동안 프레임 사이가 가장 길었던 시간. 50 ms를 넘으면 돌릴 때 끊겨 보인다 |
