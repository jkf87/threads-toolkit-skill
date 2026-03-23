# threads-toolkit

Meta Threads 운영을 한 번에 다루는 OpenClaw 스킬입니다.

포함 범위:

- 3단 Threads 게시
- 첫 글 이미지 첨부
- 이미지 URL이 Threads에서 막히면 재호스팅 fallback
- `.env` 기반 액세스 토큰 운영
- 장기 토큰 갱신 스크립트

## 포함 파일

- `SKILL.md` — 에이전트용 지침
- `scripts/post_threads.py` — 3단 스레드 게시
- `scripts/refresh_threads_token.py` — 액세스 토큰 갱신
- `references/content-patterns.md` — 문안 패턴
- `references/api-notes.md` — 토큰/운영 메모

## 필요한 준비

### 1) Python 3

두 스크립트 모두 Python 3로 실행합니다.

### 2) Meta 개발자 앱 / Threads API 설정

필요한 기본 준비:

1. Meta for Developers에서 앱 생성
2. Threads API 사용 가능 상태로 설정
3. 게시할 Threads 계정 연결
4. 액세스 토큰 발급
5. Threads 사용자 ID 확인

정확한 UI와 권한 이름은 시점에 따라 바뀔 수 있으니 Meta 공식 문서를 기준으로 최신 절차를 확인하세요.

### 3) `.env` 파일

예시:

```env
THREADS_ACCESS_TOKEN=your_access_token
THREADS_USER_ID=your_threads_user_id
THREADS_API_BASE=https://graph.threads.net/v1.0
```

토큰 갱신 스크립트는 구현 방식에 따라 추가 앱 필드를 사용할 수 있으니 `refresh_threads_token.py`의 요구값을 함께 확인하세요.

## 게시 사용 예시

```bash
python3 scripts/post_threads.py \
  --env /Users/conanssam-m4/Downloads/thread-api/.env \
  --post "첫 번째 글" \
  --post "두 번째 글" \
  --post "세 번째 글"
```

이미지 포함:

```bash
python3 scripts/post_threads.py \
  --env /Users/conanssam-m4/Downloads/thread-api/.env \
  --image-url "https://example.com/image.png" \
  --post "첫 번째 글" \
  --post "두 번째 글" \
  --post "세 번째 글"
```

이미지 호스트가 불안하면:

```bash
python3 scripts/post_threads.py \
  --env /Users/conanssam-m4/Downloads/thread-api/.env \
  --image-url "https://example.com/image.png" \
  --rehost-image \
  --post "첫 번째 글" \
  --post "두 번째 글" \
  --post "세 번째 글"
```

드라이런:

```bash
python3 scripts/post_threads.py \
  --env /Users/conanssam-m4/Downloads/thread-api/.env \
  --image-url "https://example.com/image.png" \
  --post "첫 번째 글" \
  --post "두 번째 글" \
  --post "세 번째 글" \
  --dry-run
```

## 토큰 갱신 예시

```bash
python3 scripts/refresh_threads_token.py \
  --env /Users/conanssam-m4/Downloads/thread-api/.env
```

로그 파일을 남기는 운영 예시는 스크립트 옵션과 기존 크론 방식에 맞춰 조정하세요.

## 운영 팁

- 링크는 보통 3번째 글에 넣는 편이 가장 안정적입니다.
- 이미지가 여러 장이면 게시 전 순서를 다시 확인하는 편이 안전합니다.
- 공개 재호스팅 이미지는 외부 접근이 가능해집니다.
- 토큰은 저장소에 커밋하지 마세요.

## 패키징

```bash
python3 ~/.npm-global/lib/node_modules/openclaw/skills/skill-creator/scripts/package_skill.py \
  /path/to/threads-toolkit \
  /path/to/dist
```
