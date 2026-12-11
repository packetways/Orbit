# 같이 두는 라이브러리

시연장 와이파이가 인터넷에 막혀 있어도 뷰어가 돌도록, CDN에서 받지 않고 이 폴더에 둔다. 모두 MIT 라이선스이고 각 폴더에
원래 LICENSE를 그대로 두었다. 2026-12-11에 jsDelivr(npm 패키지를 그대로 내주는 CDN)에서 받았다.

| 파일 | 원본 |
|---|---|
| `spark/spark.module.min.js` | `@sparkjsdev/spark@2.4.0` `dist/spark.module.min.js` |
| `three/three.module.min.js` | `three@0.187.0` `build/three.module.js`를 jsDelivr가 줄인 판 |
| `three/three.core.js` | `three@0.187.0` `build/three.core.js`를 jsDelivr가 줄인 판. `three.module.min.js`가 이 이름으로 불러서 이름을 그대로 둠 |
| `three/addons/controls/OrbitControls.js` | `three@0.187.0` `examples/jsm/controls/OrbitControls.js` |
| `three/addons/postprocessing/Pass.js` | `three@0.187.0` `examples/jsm/postprocessing/Pass.js` (Spark가 씀) |

페이지는 import map으로 `three`를 `three/three.module.min.js`에, `three/addons/`를 `three/addons/`에 잇는다
(`../viewer/demo.html` 참고). Vue처럼 번들러를 쓰면 이 폴더 대신 npm의 `three`와 `@sparkjsdev/spark`를 같은 판으로 설치한다.

SHA-256:

```
a2f01f68dbcd5e060d55348f803e509fc789b97904e01b98763fcf0314351aaf *spark/spark.module.min.js
49bfc58c4097915b4fcf08ed1ee245c0da687f02d35908f38266dbd3d5324ac2 *three/three.module.min.js
60880f0fd017e6ad08a80c2f0f7015c336ba0a5b6dbdde733b9272ca89eb95e2 *three/three.core.js
e7fca2fe9e7670a828af9b28084669a5909445b7f36f1f26cee9bf8f2961c32c *three/addons/controls/OrbitControls.js
444b409c235ead986893c472e720da1b779a56985c7d10b279c7944b52bd61c5 *three/addons/postprocessing/Pass.js
```
