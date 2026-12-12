# 같이 두는 라이브러리

시연장 와이파이가 인터넷에 막혀 있어도 뷰어가 돌도록, CDN에서 받지 않고 이 폴더에 둔다. Draco 해독기 두 파일(Apache-2.0)과 글꼴(SIL OFL 1.1)을 빼면
모두 MIT 라이선스이고 각 폴더에 원래 LICENSE를 그대로 두었다. three.js와 Spark는 2026-12-11에 jsDelivr(npm 패키지를 그대로 내주는 CDN)에서 받았다. Vue는 2026-12-12에 npm 공식 저장소(registry.npmjs.org)의 `vue-3.5.47.tgz`를 받아, 묶음 전체의 sha512가 npm에 적힌 값과 같은지 확인한 뒤 세 파일만 꺼냈다. 두 Vue 파일의 SHA-256은 jsDelivr 파일 목록의 값과도 같다.
GLB용 파일 6개는 받은 뒤 크기와 SHA-256이 jsDelivr 파일 목록(`data.jsdelivr.com`)의 값과 같은지 확인했다.

| 파일 | 원본 |
|---|---|
| `vue/vue.esm-browser.prod.js` | `vue@3.5.47` `dist/vue.esm-browser.prod.js`. 휴대폰 화면(`../app/`)이 쓴다. 템플릿 해석기가 들어 있어 빌드 없이 돈다 |
| `vue/vue.esm-browser.js` | `vue@3.5.47` `dist/vue.esm-browser.js`. 같은 판의 개발용(줄이지 않음, 잘못 쓰면 콘솔에 경고). 화면을 고칠 때 `../app/index.html`의 import map 한 줄을 이것으로 바꾼다 |
| `vue/LICENSE` | `vue@3.5.47` `LICENSE` (MIT) |
| `spark/spark.module.min.js` | `@sparkjsdev/spark@2.4.0` `dist/spark.module.min.js` |
| `three/three.module.min.js` | `three@0.187.0` `build/three.module.js`를 jsDelivr가 줄인 판 |
| `three/three.core.js` | `three@0.187.0` `build/three.core.js`를 jsDelivr가 줄인 판. `three.module.min.js`가 이 이름으로 불러서 이름을 그대로 둠 |
| `three/addons/controls/OrbitControls.js` | `three@0.187.0` `examples/jsm/controls/OrbitControls.js` |
| `three/addons/postprocessing/Pass.js` | `three@0.187.0` `examples/jsm/postprocessing/Pass.js` (Spark가 씀) |
| `three/addons/loaders/GLTFLoader.js` | `three@0.187.0` `examples/jsm/loaders/GLTFLoader.js` (GLB 메시 뷰어 `../viewer/glb.html`이 씀) |
| `three/addons/utils/BufferGeometryUtils.js`, `three/addons/utils/SkeletonUtils.js` | `three@0.187.0` `examples/jsm/utils/` (GLTFLoader가 부름) |
| `three/addons/loaders/DRACOLoader.js` | `three@0.187.0` `examples/jsm/loaders/DRACOLoader.js` (Draco로 줄인 GLB 풀기) |
| `fonts/` | 화면(`../app/`)의 글꼴. Gothic A1(한글)과 Space Grotesk(숫자·영문)를 2026-12-12에 [`scripts/make_fonts.py`](../../scripts/make_fonts.py)로 Google Fonts(`fonts.googleapis.com/css2?text=…`)에서 화면에 쓰는 글자만 잘라 받았다. 22개 `.woff2`(모두 692 KB)와 그 `@font-face`를 적은 `fonts.css`. **SIL Open Font License 1.1**이고 전문은 `OFL-gothic-a1.txt`, `OFL-space-grotesk.txt`(github.com/google/fonts의 OFL.txt 그대로)에 있다. 두 파일 머리에 따로 정한 예약 글꼴 이름(Reserved Font Name)은 적혀 있지 않다 |
| `three/addons/libs/draco/gltf/draco_wasm_wrapper.js`, `draco_decoder.wasm` | `three@0.187.0` `examples/jsm/libs/draco/gltf/`. Google Draco의 해독기로 **Apache-2.0**이다. 전문은 저장소 맨 위 `LICENSE`와 같다 |

페이지는 import map으로 `three`를 `three/three.module.min.js`에, `three/addons/`를 `three/addons/`에 잇는다
(`../viewer/demo.html` 참고). 휴대폰 화면은 `vue`도 `vue/vue.esm-browser.prod.js`에 잇는다(`../app/index.html`). Vue처럼 번들러를 쓰면 이 폴더 대신 npm의 `three`와 `@sparkjsdev/spark`를 같은 판으로 설치한다.

SHA-256:

```
0c38fce8c5ad28a949c86b5fbc32f0efef7f71883c25effca987666a930ef0bd *vue/vue.esm-browser.prod.js
ff16c928dae5fc003075fcbb43cf733dcff5efd5bca637f7c6eb37f546254d60 *vue/vue.esm-browser.js
a2f01f68dbcd5e060d55348f803e509fc789b97904e01b98763fcf0314351aaf *spark/spark.module.min.js
49bfc58c4097915b4fcf08ed1ee245c0da687f02d35908f38266dbd3d5324ac2 *three/three.module.min.js
60880f0fd017e6ad08a80c2f0f7015c336ba0a5b6dbdde733b9272ca89eb95e2 *three/three.core.js
e7fca2fe9e7670a828af9b28084669a5909445b7f36f1f26cee9bf8f2961c32c *three/addons/controls/OrbitControls.js
444b409c235ead986893c472e720da1b779a56985c7d10b279c7944b52bd61c5 *three/addons/postprocessing/Pass.js
532ac726e120039acbcd6cf54328c57acbf7b438176afaa6951257126d11bff1 *three/addons/loaders/GLTFLoader.js
344684542690b7381d86970bbc428a87c89293730f9e9ec8be592b9e5b3263a9 *three/addons/loaders/DRACOLoader.js
7bda2a8ba836b2bcf67cb938d4b9e1bb5d1b1bc616817103ed858c0b58296ce7 *three/addons/utils/BufferGeometryUtils.js
b1632a703206c3d830de9fcbe515696770d04b71a15ee6b50afa6d2c3298c86f *three/addons/utils/SkeletonUtils.js
8bb2952d2ba7d67e1414f8df819410cb0434a666be53f671fff75f68843d76f6 *three/addons/libs/draco/gltf/draco_wasm_wrapper.js
a680d927bed9cb864ddbd63521868891af2bfbe755092761b4837487618df8ac *three/addons/libs/draco/gltf/draco_decoder.wasm
```
