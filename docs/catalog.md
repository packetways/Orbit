# 닮은 물체 카탈로그 830개 넣기 (백엔드 담당용)

결과 화면의 "닮은 물체"는 서버의 카탈로그 폴더에 있는 물체들과 작업 결과의 특징 벡터를 비교해 고릅니다(Orbit-backend `server.py`의 `similar()`). 지금 카탈로그는 예시 6개뿐이라 대부분 "비슷한 물체 없음"이 나옵니다. 여기서 실제 물체 830개를 더합니다. **벡터는 이미 들어 있습니다(830개 모두).** 백엔드 코드는 바꾸지 않습니다. 폴더를 복사하고 서버를 다시 켜면 됩니다.

## 무엇이 들어 있나

- `catalog/gso/gso-<이름>/`: 물체 하나당 폴더 하나, 모두 830개입니다.
  - `thumb.jpg`: 물체 사진입니다. 긴 변이 256px입니다.
  - `source.json`: 이름, 종류, 브랜드, 출처 주소, 라이선스를 적었습니다.
  - `model_embedding.json`: 서비스와 같은 방법(`IdolLite.embed()`, DINOv3)으로 만든 특징 벡터입니다.
  - `info.json`: 서버가 목록에 넣을 때 읽는 이름과 출처입니다.
- `catalog/gso/sources.csv`: 출처 표입니다. 한 줄에 물체 하나씩입니다.
- `catalog/fixtures/catalog_gso.json`: 같은 내용의 Django fixture입니다(`model`, `pk`, `fields`). 벡터도 들어 있습니다.

출처는 [Google Scanned Objects](https://fuel.gazebosim.org/1.0/GoogleResearch/models)(Google Research, 1,033개)입니다. 모든 물체가 **CC BY 4.0**이어서, 출처를 밝히면 복사, 재배포, 상업적 이용이 됩니다. `scripts/build_catalog.py`가 물체마다 라이선스를 직접 읽고, 하나라도 다르면 멈춥니다.

고른 기준은 이렇습니다.
- 신발이 아닌 물체는 전부 넣었습니다(779개).
- 신발(254개, 전체의 4분의 1)은 5개 중 1개만 넣었습니다(51개). 다 넣으면 상위 5개가 신발로 채워지기 쉽습니다.

사진은 실제로 스캔한 물체를 흰 바탕에 놓고 찍은 그림입니다. 사진을 새로 생성하지 않았습니다. 3D 파일은 없어서, 화면에서는 "사진만 있는 닮은 물체"로 보입니다.

## 1단계: 서버에 넣고 다시 켜기

서버의 카탈로그 폴더는 `Orbit-backend/.cache/django/catalog/`입니다. `engine.py`에서 `DATA = BASE/'.cache'/'django'`로 정해져 있습니다.

```powershell
cd <Orbit 폴더>
git pull
# info.json이 있는 폴더 830개를 복사
Get-ChildItem <Orbit 폴더>\catalog\gso -Directory |
  Where-Object { Test-Path "$($_.FullName)\info.json" } |
  Copy-Item -Destination <Orbit-backend 폴더>\.cache\django\catalog -Recurse -Force
```

그다음 서버를 다시 켭니다(`backend/start.ps1`). 사실 `similar()`가 요청마다 폴더를 읽기 때문에 다시 켜지 않아도 반영됩니다. 다만 다시 켜서 확인하는 편이 확실합니다.

확인하는 법:
- 사진을 하나 올리고, 결과 화면의 "닮은 물체"에 GSO 물체 이름이 나오는지 봅니다. 서버는 폴더 이름에서 `gso-` 뒤를 이름으로 씁니다.
- 고르면 3D 대신 사진과 "이 물체는 사진만 있습니다" 안내가 나오면 정상입니다.
- 기존 예시 6개(3D 있음)는 그대로 섞여 나옵니다.

참고: `similar()`는 요청마다 카탈로그 폴더의 벡터를 모두 읽습니다. 836개면 파일 836개, 약 6MB입니다. 느리면 서버 쪽에서 벡터를 시작할 때 한 번만 읽어 두는 것을 생각해 볼 수 있습니다. 이건 백엔드 담당자가 정할 일이라 여기서는 바꾸지 않았습니다.

## 2단계(선택): fixture를 loaddata로 넣기

명세서의 "fixture" 항목은 `catalog/fixtures/catalog_gso.json`입니다. 지금 서버는 데이터베이스 없이 폴더로 동작하므로(`INSTALLED_APPS=[]`) 이 단계가 없어도 서비스는 돌아갑니다. 데이터베이스에 넣으려면 `catalog` 앱에 아래 모델을 두고 넣습니다.

```python
# catalog/models.py
from django.db import models

class CatalogItem(models.Model):
    id = models.CharField(primary_key=True, max_length=120)      # pk: 폴더 이름 (gso-...)
    title = models.CharField(max_length=200)
    category = models.CharField(max_length=60, blank=True)
    brand = models.CharField(max_length=80, blank=True)
    source = models.CharField(max_length=60)
    source_url = models.URLField()
    license = models.CharField(max_length=80)
    license_url = models.URLField()
    thumbnail = models.CharField(max_length=200)                 # catalog/<폴더>/thumb.jpg
    has_3d = models.BooleanField(default=False)
    embedding_model = models.CharField(max_length=80, null=True)
    embedding_b64 = models.TextField(null=True)                  # 1280 float32, little-endian, base64
```

```bash
python manage.py makemigrations catalog && python manage.py migrate
python manage.py loaddata catalog/fixtures/catalog_gso.json
```

fixture의 `embedding_b64`에는 830개의 벡터가 모두 들어 있습니다.

## 다시 만들기

`python scripts/build_catalog.py`를 돌리면 목록, 라이선스 확인, 사진, `source.json`, 출처 표, fixture를 처음부터 다시 만듭니다. 받은 파일은 `.cache/gso`에 남겨 두어서, 두 번째부터는 네트워크를 쓰지 않습니다.

새로 만든 폴더에는 벡터가 없습니다. 목록을 바꿨을 때만 Idol과 DINOv3 가중치가 있는 GPU PC에서 벡터를 다시 만듭니다.

```powershell
.\.venv\Scripts\python.exe scripts\embed_catalog.py
```

- 모델을 올리는 데 약 2분, 사진 한 장에 약 2초가 걸립니다. 830장이면 약 30분입니다.
- 이미 벡터가 있는 폴더는 건너뜁니다.
- 끝나면 `model_embedding.json`, `info.json`, fixture의 `embedding_b64`, 예제 사진 12장의 상위 5개 표([catalog_check.md](catalog_check.md))가 채워집니다.

**`info.json`은 마지막에 씁니다.** 서버는 `info.json`이 있는 폴더를 바로 목록에 넣고 `model_embedding.json`을 읽습니다. 그래서 벡터가 없는 폴더에 `info.json`이 있으면 닮은 물체 요청이 오류를 냅니다. 이 순서를 지키면 그런 폴더가 생기지 않습니다.
