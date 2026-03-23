#!/usr/bin/env python3
import argparse
import json
import mimetypes
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib import error, parse, request


DEFAULT_ENV = Path('/Users/conanssam-m4/Downloads/thread-api/.env')
DEFAULT_API_BASE = 'https://graph.threads.net/v1.0'
CATBOX_UPLOAD_URL = 'https://catbox.moe/user/api.php'
MEDIA_URI_ERROR_SUBCODE = 2207052


def load_env(path: Path) -> dict:
    env = {}
    for raw in path.read_text(encoding='utf-8').splitlines():
        line = raw.strip()
        if not line or line.startswith('#') or '=' not in line:
            continue
        key, value = line.split('=', 1)
        env[key.strip()] = value.strip()
    return env


def graph_post(api_base: str, endpoint: str, payload: dict) -> dict:
    req = request.Request(
        f'{api_base}{endpoint}',
        data=json.dumps(payload).encode('utf-8'),
        headers={'Content-Type': 'application/json'},
        method='POST',
    )
    try:
        with request.urlopen(req, timeout=60) as resp:
            return json.loads(resp.read().decode('utf-8'))
    except error.HTTPError as exc:
        body = exc.read().decode('utf-8', errors='replace')
        try:
            parsed = json.loads(body)
        except json.JSONDecodeError:
            parsed = {'raw': body}
        err = RuntimeError(f'Threads API error {exc.code}: {body}')
        setattr(err, 'details', parsed)
        setattr(err, 'status_code', exc.code)
        raise err from exc


def create_post(
    api_base: str,
    user_id: str,
    access_token: str,
    text: str,
    reply_to_id: str | None = None,
    image_url: str | None = None,
) -> dict:
    payload = {
        'media_type': 'IMAGE' if image_url else 'TEXT',
        'text': text,
        'access_token': access_token,
    }
    if image_url:
        payload['image_url'] = image_url
    if reply_to_id:
        payload['reply_to_id'] = reply_to_id
    return graph_post(api_base, f'/{user_id}/threads', payload)


def publish_post(api_base: str, user_id: str, access_token: str, creation_id: str) -> dict:
    payload = {
        'creation_id': creation_id,
        'access_token': access_token,
    }
    return graph_post(api_base, f'/{user_id}/threads_publish', payload)


def validate_posts(posts: list[str]) -> None:
    if len(posts) < 1:
        raise SystemExit('At least one --post is required.')
    if len(posts) != 3:
        raise SystemExit(f'Exactly 3 --post values are required for the 3-part workflow (got {len(posts)}).')
    for idx, post in enumerate(posts, start=1):
        if not post.strip():
            raise SystemExit(f'Post {idx} is empty.')
        if len(post) > 500:
            raise SystemExit(f'Post {idx} exceeds 500 characters ({len(post)}).')


def is_url(value: str) -> bool:
    return value.startswith('http://') or value.startswith('https://')


def upload_to_catbox(file_path: Path) -> str:
    content_type = mimetypes.guess_type(file_path.name)[0] or 'application/octet-stream'
    cmd = [
        'curl',
        '-fsS',
        '-m',
        '120',
        '-F',
        'reqtype=fileupload',
        '-F',
        f'fileToUpload=@{file_path};type={content_type}',
        CATBOX_UPLOAD_URL,
    ]
    result = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if result.returncode != 0:
        stderr = result.stderr.strip() or 'unknown curl error'
        raise RuntimeError(f'Catbox upload failed: {stderr}')
    output = result.stdout.strip()
    if not is_url(output):
        raise RuntimeError(f'Catbox upload failed: {output}')
    return output


def download_remote_file(url: str) -> Path:
    suffix = Path(parse.urlparse(url).path).suffix or '.bin'
    with request.urlopen(url, timeout=120) as resp:
        data = resp.read()
    fd, temp_path = tempfile.mkstemp(prefix='threads-image-', suffix=suffix)
    os.close(fd)
    path = Path(temp_path)
    path.write_bytes(data)
    return path


def normalize_image_url(image_url: str | None, force_rehost: bool = False) -> tuple[str | None, dict | None]:
    if not image_url:
        return None, None

    local_temp: Path | None = None
    source = image_url
    try:
        if force_rehost:
            local_temp = download_remote_file(image_url) if is_url(image_url) else Path(image_url).expanduser().resolve()
            hosted = upload_to_catbox(local_temp)
            return hosted, {'source': source, 'hosted': hosted, 'strategy': 'catbox'}
        return image_url, None
    finally:
        if force_rehost and local_temp and local_temp.exists() and str(local_temp).startswith(tempfile.gettempdir()):
            local_temp.unlink(missing_ok=True)


def should_retry_with_rehost(exc: RuntimeError) -> bool:
    details = getattr(exc, 'details', {}) or {}
    err = details.get('error', {}) if isinstance(details, dict) else {}
    subcode = err.get('error_subcode')
    return subcode == MEDIA_URI_ERROR_SUBCODE


def main() -> int:
    parser = argparse.ArgumentParser(description='Publish a 3-part Threads post with optional root image support.')
    parser.add_argument('--env', type=Path, default=DEFAULT_ENV, help='Path to .env containing Threads credentials')
    parser.add_argument('--post', action='append', required=True, help='Post text. Repeat exactly 3 times.')
    parser.add_argument('--image-url', help='Optional public image URL for the first/root post')
    parser.add_argument('--rehost-image', action='store_true', help='Download the image and rehost it to catbox before publishing')
    parser.add_argument('--delay-seconds', type=float, default=35.0, help='Delay before publishing replies')
    parser.add_argument('--dry-run', action='store_true', help='Validate and print payload only')
    args = parser.parse_args()

    validate_posts(args.post)

    if not args.env.exists():
        raise SystemExit(f'Env file not found: {args.env}')

    env = load_env(args.env)
    access_token = env.get('THREADS_ACCESS_TOKEN')
    user_id = env.get('THREADS_USER_ID')
    api_base = env.get('THREADS_API_BASE', DEFAULT_API_BASE)

    if not access_token or not user_id:
        raise SystemExit('THREADS_ACCESS_TOKEN and THREADS_USER_ID are required in the env file.')

    image_url, image_meta = normalize_image_url(args.image_url, force_rehost=args.rehost_image)

    if args.dry_run:
        print(json.dumps({
            'ok': True,
            'mode': 'dry-run',
            'env': str(args.env),
            'count': len(args.post),
            'posts': args.post,
            'imageUrl': image_url,
            'imageMeta': image_meta,
            'delaySeconds': args.delay_seconds,
        }, ensure_ascii=False, indent=2))
        return 0

    out = []
    if image_meta:
        out.append({'step': 'image.rehost', **image_meta})

    try:
        main_create = create_post(api_base, user_id, access_token, args.post[0], image_url=image_url)
    except RuntimeError as exc:
        if image_url and not args.rehost_image and should_retry_with_rehost(exc):
            image_url, image_meta = normalize_image_url(image_url, force_rehost=True)
            out.append({'step': 'image.rehost.retry', **image_meta})
            main_create = create_post(api_base, user_id, access_token, args.post[0], image_url=image_url)
        else:
            raise

    out.append({'step': 'main.create', 'id': main_create['id'], 'imageUrl': image_url})
    main_publish = publish_post(api_base, user_id, access_token, main_create['id'])
    out.append({'step': 'main.publish', 'id': main_publish['id']})
    parent_id = main_publish['id']

    for idx, post in enumerate(args.post[1:], start=1):
        reply_create = create_post(api_base, user_id, access_token, post, reply_to_id=parent_id)
        out.append({'step': f'reply{idx}.create', 'id': reply_create['id'], 'replyTo': parent_id})
        time.sleep(args.delay_seconds)
        reply_publish = publish_post(api_base, user_id, access_token, reply_create['id'])
        out.append({'step': f'reply{idx}.publish', 'id': reply_publish['id']})
        parent_id = reply_publish['id']

    print(json.dumps({'ok': True, 'out': out}, ensure_ascii=False, indent=2))
    return 0


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except RuntimeError as exc:
        print(str(exc), file=sys.stderr)
        raise SystemExit(1)
