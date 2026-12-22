// 작동 원리 (#/about, 지시 17의 1번): how a photo becomes 3D in a few seconds, and how similar objects are found.
// Every number is from the handoff's reports (보고 1~55) or the 10-user test; none is made up here.
import Icon from './Icon.js';

const TIMES = [ // one photo, RTX 5060 Ti, 40 test pictures (the handoff's "모델 결과")
  { name: '원본 Idol', s: 66.5, note: '기준' },
  { name: 'int8 + 20스텝', s: 23.4, note: '2.8배 빠름' },
  { name: 'int8 + 10스텝', s: 11.7, note: '5.7배 빠름' },
  { name: '증류 K=10 학생 (서비스)', s: 8.1, note: '8.2배 빠름', on: true },
];

export default {
  components: { Icon },
  props: { videoOpen: Boolean }, // the server takes videos now (지시 20)
  setup() {
    const max = Math.max(...TIMES.map(t => t.s));
    return { TIMES, max };
  },
  template: `
    <section class="screen about">
      <header class="a-hero">
        <p class="eyebrow">작동 원리</p>
        <h1>{{ videoOpen ? '사진이나 동영상이 3D가 되는 방법' : '사진 한 장이 몇 초 만에 3D가 되는 방법' }}</h1>
        <p class="lead">큰 3D 생성 모델을 작은 모델로 줄여(경량화) 빠르게 만들고, 만들 때 함께 나오는 사진의 특징으로 비슷한 물체를 찾습니다.<template v-if="videoOpen"> 동영상은 여러 장면에서 카메라 위치를 찾은 뒤(LoopMap) 그 장면들에 맞게 3D를 학습하며, 보통 5~15분 걸립니다.</template></p>
      </header>

      <section class="a-sec">
        <h2><span class="n">1</span>경량화: 66.5초를 8.1초로</h2>
        <p>원본 모델(Idol)은 잡음을 여러 번 걷어 내며 3D를 만듭니다. 원본이 만든 결과를 정답으로 삼아, 훨씬 적은 단계로 비슷한 결과를 내도록 "학생" 모델을 따로 가르쳤습니다(증류). 블라인드 비교에서 학생 결과는 int8 + 10스텝과 눈으로 구별되지 않았습니다.</p>
        <ol class="bars" aria-label="사진 한 장 만드는 시간">
          <li v-for="t in TIMES" :key="t.name" :class="{ on: t.on }">
            <span class="name">{{ t.name }}</span>
            <span class="track"><span class="fill" :style="{ width: (t.s / max * 100) + '%' }"></span></span>
            <span class="v"><b class="num">{{ t.s }}</b>초 <small>{{ t.note }}</small></span>
          </li>
        </ol>
        <p class="muted small">시험 사진 40장, RTX 5060 Ti 기준. 서버(RTX 5070 Ti)에서 10명이 동시에 올린 시험에서는 한 장에 약 6.5~7초였고, 대기 시간도 이 값으로 계산합니다.</p>
        <dl class="facts">
          <div><dt>가우시안 수</dt><dd><b class="num">131,072</b>개 · 파일 17.0 → 8.5 MiB, 화질 차이 거의 없음(LPIPS 0.0660 → 0.0661)</dd></div>
          <div><dt>내려받기</dt><dd>GLB(2만 면, Draco 압축 50~71 KB)와 STL(3D 프린터)</dd></div>
          <div><dt>카메라 다시 맞추기</dt><dd>사진과 3D의 크기·방향을 맞추면 겹침(IoU)이 0.35 → 0.95로 오르고 사진당 약 1초 더 걸립니다. <b>지금 서비스에서는 꺼져 있어</b> 3D는 정면에서 시작합니다.</dd></div>
        </dl>
      </section>

      <section class="a-sec">
        <h2><span class="n">2</span>닮은 물체 추천</h2>
        <ol class="flow">
          <li><Icon name="image" /><b>사진</b><span>물체만 오려 모델에 넣습니다</span></li>
          <li><Icon name="cube" /><b>특징 벡터</b><span>3D를 만들 때 DINOv3가 사진을 숫자 묶음 하나로 요약합니다(따로 계산하지 않음)</span></li>
          <li><Icon name="search" /><b>비교</b><span>추천 목록의 벡터와 내적(코사인 유사도)을 재서 높은 순으로 5개</span></li>
          <li><Icon name="check" /><b>결과</b><span>가장 높은 값이 0.2 아래면 "비슷한 물체 없음"과 함께 가까운 3개를 흐리게</span></li>
        </ol>
        <p class="muted small">지금 서버의 추천 목록은 3D가 있는 예시 6개입니다. 여기에 실제 물체 830개(Google Scanned Objects, Google Research, CC BY 4.0)를 사진과 벡터로 더할 준비가 되어 있습니다. 서버에 들어가면 3D 없이 사진만 있는 닮은 물체로 나옵니다. 커뮤니티에 올라온 3D를 목록으로 쓰는 것은 그다음 단계입니다.</p>
      </section>

      <section class="a-sec a-links">
        <a class="pill" href="#/"><Icon name="camera" />만들어 보기</a>
        <a class="pill outline" href="#/community"><Icon name="people" />커뮤니티 둘러보기</a>
      </section>
    </section>
  `,
};
