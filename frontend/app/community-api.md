# 커뮤니티 API 계약 (지시 18)

프론트엔드(`app/community-api.js`)가 부르는 주소와 주고받는 JSON입니다. 백엔드(Orbit-backend)가 이대로 만들면 화면이 바로 붙습니다.
백엔드가 아직 없으면 프론트는 **예시 모드**로 `app/fixtures/community.json`을 보여 주고, 글쓰기·추천·댓글은 보내지 않습니다.

## 0. 켜졌는지 알리는 방법

프론트는 커뮤니티 주소를 부르기 전에 `GET /api/v1/health`를 먼저 봅니다.

```json
{ "photo_worker": "ready", "queue_length": 0, "video_worker": "disabled", "community": "ready" }
```

- `community: "ready"`가 있을 때만 `/api/v1/community/*`를 부릅니다. 없으면 예시 모드(콘솔에 404가 찍히지 않게 하려는 것).
- 켠 뒤에도 커뮤니티 주소가 404(`not_found`) 또는 501을 주면 예시 모드로 돌아갑니다. `post_not_found`, `comment_not_found`는 진짜 "없는 글"로 봅니다.

## 1. 공통

- 기본 주소: `/api/v1/community`
- 요청·응답 본문: `application/json; charset=utf-8`
- 시각: ISO 8601, 시간대 포함 (`2026-12-21T14:03:00+09:00`)
- 오류 형식 (모든 4xx/5xx):

```json
{ "error": { "code": "wrong_password", "message": "비밀번호가 맞지 않습니다." } }
```

`message`는 화면에 그대로 보여 주므로 한국어 문장으로 주세요.

### 오류 코드

| HTTP | code | 언제 |
|---|---|---|
| 400 | `invalid` | 필드가 비었거나 길이 초과 (message에 어느 필드인지) |
| 403 | `wrong_password` | 수정·삭제 때 비밀번호 틀림 |
| 404 | `post_not_found` / `comment_not_found` | 없는 글·댓글, 지운 글 |
| 409 | `already_voted` | 같은 글에 이미 추천/비추천함 |
| 429 | `too_many` | 너무 자주 씀 (권장: 같은 IP 글 1분 1개, 댓글 10초 1개) |

### 길이 제한 (서버가 검사, 프론트도 같은 값으로 막음)

| 필드 | 제한 |
|---|---|
| nickname | 1–12자, 앞뒤 공백 제거 |
| password | 4–32자 |
| title | 1–60자 |
| body (글) | 1–3000자 |
| body (댓글) | 1–500자 |
| tag | `show`(결과 자랑) · `tip`(촬영 팁) · `ask`(질문) |

## 2. 보안 (꼭)

1. **비밀번호는 해시로만 저장** — Django `make_password` / `check_password` (PBKDF2) 그대로. 평문·되돌릴 수 있는 암호화 금지. 응답에 비밀번호나 해시를 절대 넣지 않습니다.
2. **글·댓글은 텍스트로만** — 프론트는 `{{ }}`(텍스트)로만 그리고 HTML로 넣지 않습니다. 서버도 HTML을 해석하지 말고 받은 문자열 그대로 저장하세요.
3. 비밀번호 비교는 실패해도 같은 시간이 걸리게 (`check_password`가 이미 그렇게 함).
4. 추천 중복은 서버가 막습니다 (IP + 브라우저 쿠키 등). 프론트의 `localStorage` 기록은 표시용일 뿐입니다.

## 3. 3D를 붙인 글과 1시간 삭제

결과 파일은 1시간 뒤 지워집니다. **커뮤니티 글에 붙은 job의 파일은 지우지 마세요.**
글을 만들 때 `job_id`가 오면 그 job의 `model`, `camera`, `thumbnail`, `input` 파일을 커뮤니티 보관 위치로 옮기거나(권장) 삭제 예외로 표시하고,
응답의 `model.*_url`은 옮긴 뒤 주소로 줍니다. 글을 지우면 그 파일도 지웁니다.
`job_id`가 없거나 끝나지 않은(done 아님) job이면 400 `invalid`.

## 4. 주소

### 글 모양 (목록·상세 공통)

```json
{
  "id": 12,
  "tag": "show",
  "title": "주말에 타는 스쿠터, 사진 한 장으로 3D 떠 봤어요",
  "body": "정면에서 한 장 찍었는데…",
  "nickname": "주말라이더",
  "created_at": "2026-12-21T13:31:00+09:00",
  "views": 318,
  "up": 42,
  "down": 1,
  "best": true,
  "comment_count": 5,
  "model": {
    "job_id": "p_ab12",
    "thumbnail_url": "/media/community/12/thumb.jpg",
    "model_url": "/media/community/12/model.ply",
    "camera_url": "/media/community/12/model_camera.json"
  }
}
```

- `model`은 3D가 없는 글이면 `null`.
- `best`: 추천 20 이상 (기준값은 서버가 정함, 프론트 예시 모드는 20).

### 목록 — `GET /posts`

쿼리: `tag`(show|tip|ask), `best=1`(인기글만), `q`(제목·내용·닉네임 검색), `page`(1부터)

```json
{ "items": [ /* 글 모양, body는 앞 200자만 줘도 됨 */ ], "page": 1, "page_size": 20, "total": 87 }
```

정렬: 최신순. `200`.

### 상세 — `GET /posts/{id}`

조회수를 1 올리고(같은 브라우저 중복은 서버 재량), 글 모양 + 댓글:

```json
{
  "...": "글 모양 전체",
  "comments": [
    { "id": 3, "nickname": "딸기농부", "body": "사진은 어디서 찍으셨어요?", "created_at": "…", "up": 0,
      "is_author": false,
      "replies": [ { "id": 4, "nickname": "주말라이더", "body": "주차장 흰 벽 앞에서요.", "created_at": "…", "up": 0, "is_author": true, "replies": [] } ] }
  ]
}
```

- 대댓글은 한 단계만. `is_author`: 댓글 닉네임이 글쓴이 닉네임과 같으면 true(표시용).
- 지운 댓글에 답글이 있으면 `body: ""`, `nickname: ""`, `deleted: true`로 남겨 주세요(프론트는 "지운 댓글입니다"로 표시).
- `200`, 없으면 `404 post_not_found`.

### 쓰기 — `POST /posts`

```json
{ "tag": "show", "title": "…", "body": "…", "nickname": "주말라이더", "password": "1234", "job_id": "p_ab12" }
```

`job_id`는 생략 가능. `201` + 글 모양.

### 고치기 — `PATCH /posts/{id}`

```json
{ "password": "1234", "tag": "tip", "title": "…", "body": "…" }
```

닉네임과 붙인 3D는 못 바꿉니다. `200` + 글 모양. 비밀번호 틀리면 `403 wrong_password`.

### 지우기 — `DELETE /posts/{id}`

```json
{ "password": "1234" }
```

`204`. 틀리면 `403 wrong_password`. 댓글과 3D 파일도 함께 지웁니다.

### 추천·비추천 — `POST /posts/{id}/votes`

```json
{ "value": 1 }
```

`value`: `1` 추천, `-1` 비추천. `200` + `{ "up": 43, "down": 1, "best": true }`. 이미 했으면 `409 already_voted`.

### 댓글 달기 — `POST /posts/{id}/comments`

```json
{ "nickname": "딸기농부", "password": "abcd", "body": "…", "parent_id": null }
```

`parent_id`는 답글일 때 위 댓글 id(그 댓글이 이미 답글이면 400). `201` + 댓글 모양.

### 댓글 지우기 — `DELETE /comments/{id}`

```json
{ "password": "abcd" }
```

`204`. 틀리면 `403 wrong_password`.

## 5. 모델 (참고, Django)

`fixtures/community.json`이 이 모양이라 `python manage.py loaddata`로 예시를 넣어 볼 수 있습니다(예시 글의 `password_hash`는 `"!example"`이라 어떤 비밀번호로도 못 지움).

```python
class Post(models.Model):
    tag = models.CharField(max_length=8, choices=[("show", "결과 자랑"), ("tip", "촬영 팁"), ("ask", "질문")])
    title = models.CharField(max_length=60)
    body = models.TextField(max_length=3000)
    nickname = models.CharField(max_length=12)
    password_hash = models.CharField(max_length=128)
    created_at = models.DateTimeField(auto_now_add=True)
    views = models.PositiveIntegerField(default=0)
    up = models.PositiveIntegerField(default=0)
    down = models.PositiveIntegerField(default=0)
    job_id = models.CharField(max_length=64, null=True, blank=True)
    thumbnail_url = models.CharField(max_length=300, null=True, blank=True)
    model_url = models.CharField(max_length=300, null=True, blank=True)
    camera_url = models.CharField(max_length=300, null=True, blank=True)

class Comment(models.Model):
    post = models.ForeignKey(Post, on_delete=models.CASCADE, related_name="comments")
    parent = models.ForeignKey("self", null=True, blank=True, on_delete=models.CASCADE, related_name="replies")
    nickname = models.CharField(max_length=12)
    password_hash = models.CharField(max_length=128)
    body = models.TextField(max_length=500)
    created_at = models.DateTimeField(auto_now_add=True)
    up = models.PositiveIntegerField(default=0)
```

## 6. 프론트 화면 주소 (해시 라우트)

| 주소 | 화면 |
|---|---|
| `#/` | 만들기 (첫 화면) |
| `#/job/<id>` | 기다리기·결과 |
| `#/community` | 목록 (`?tag=`, `?q=`, `?page=`, `?view=feed`) |
| `#/community/best` | 인기글 |
| `#/community/<id>` | 글 하나 |
| `#/community/write` | 글쓰기 (`?job=<id>` 결과 붙이기, `?edit=<id>` 고치기) |
| `#/about` | 작동 원리 |

모두 바로 열 수 있고 새로고침·뒤로 가기가 됩니다.
