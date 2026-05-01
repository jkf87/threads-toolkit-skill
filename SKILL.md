---
name: threads-toolkit
description: "Operate Meta Threads end-to-end with one skill: publish validated 3-part Threads posts, attach an image to the first post, recover from rejected image URLs by rehosting, and refresh long-lived Threads access tokens used by local automation. Use when the user asks to post to Threads, upload a promotional/social thread, attach an image to the first Threads post, refresh or rotate a Threads token, or maintain a local Threads API workflow."
---

# Threads Toolkit

Use this skill for the full local Threads workflow on this machine.

## Core capabilities

### 1. Publish a 3-part thread

Use `scripts/post_threads.py` when the user wants a Threads post published.

Default structure:

1. hook
2. explanation / method / takeaway
3. meaning / CTA / link

Rules:

- Use exactly 3 posts.
- Put the strongest curiosity gap in post 1.
- Put the external link in post 3 unless the user explicitly wants otherwise.
- Keep one thread to one topic.
- Keep paragraphs short.
- Avoid markdown tables.

If the first post needs an image:

- Prefer `--blog-url <article-url>` so the script extracts the first Quartz body image, falling back to OG/Twitter image.
- If using a generated/local image, pass `--image-url /path/to/image.png` plus `--blog-url` or `--quartz-slug`; the script copies it into `/Users/conanssam-m4/quartz/content/images/<slug>/`, commits/pushes it, and uses the GitHub raw URL.
- The script waits for the Threads image media container to reach `status=FINISHED` before publishing, avoiding `4279009 media not found`.
- `--rehost-image` still exists for legacy Catbox fallback, but Catbox is unreliable on this setup; avoid it unless explicitly testing.

Command pattern:

```bash
python3 <skill-dir>/scripts/post_threads.py \
  --env /Users/conanssam-m4/Downloads/thread-api/.env \
  --blog-url "https://jkf87.github.io/article-slug" \
  --post "첫 번째 글" \
  --post "두 번째 글" \
  --post "세 번째 글"
```

Generated/local image pattern:

```bash
python3 <skill-dir>/scripts/post_threads.py \
  --env /Users/conanssam-m4/Downloads/thread-api/.env \
  --blog-url "https://jkf87.github.io/article-slug" \
  --image-url "/path/to/generated-image.png" \
  --quartz-filename "threads-hero.png" \
  --post "첫 번째 글" \
  --post "두 번째 글" \
  --post "세 번째 글"
```

Use `--dry-run` before publishing when formatting or image ingestion is uncertain.

## 2. Refresh a Threads token

Use `scripts/refresh_threads_token.py` when the user wants to refresh or rotate a long-lived Threads token stored in a local `.env` file.

Default env file on this machine:

- `/Users/conanssam-m4/Downloads/thread-api/.env`

Expected variables:

- `THREADS_ACCESS_TOKEN`
- optional app/client fields required by the refresh flow implemented in the script

Use the script output to confirm success and capture the new expiry window.

If the user wants recurring maintenance, suggest cron after a successful manual refresh.

## 3. Pick the right path

- User says "쓰레드로 올려줘", "업로드해줘", "Threads에 올려줘" → use the publish workflow.
- User says "토큰 갱신", "refresh", "만료되기 전에 돌려줘" → use the token refresh workflow.
- User wants both stable posting and token maintenance → use both scripts and keep the env path consistent.

## Local setup

Preferred env file:

- `/Users/conanssam-m4/Downloads/thread-api/.env`

Publishing uses:

- `THREADS_ACCESS_TOKEN`
- `THREADS_USER_ID`
- optional `THREADS_API_BASE`

Operational notes:

- reply chaining uses `reply_to_id`
- replies wait before publish to avoid timing failures
- image fallback rehosts to catbox when Threads rejects the original media URI
- token refresh should be tested once manually before scheduling cron

## When to pause

Pause and ask only if a required topic, link, image choice, account target, or env path is ambiguous.

## Resources

- `scripts/post_threads.py`: publish a 3-part root+reply chain with optional root image and rehost fallback
- `scripts/refresh_threads_token.py`: refresh the Threads access token stored in `.env`
- `references/content-patterns.md`: copywriting patterns for thread composition
- `references/api-notes.md`: token lifecycle and API operation notes
- `README.md`: user-facing setup and usage notes
