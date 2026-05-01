#!/usr/bin/env python3
import argparse
import html
import json
import mimetypes
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import ssl
from pathlib import Path
from urllib import error, parse, request


# Disable SSL verification for local development
ssl._create_default_https_context = ssl._create_unverified_context


DEFAULT_ENV = Path('/Users/conanssam-m4/Downloads/thread-api/.env')
DEFAULT_API_BASE = 'https://graph.threads.net/v1.0'
DEFAULT_QUARTZ_REPO = Path('/Users/conanssam-m4/quartz')
DEFAULT_QUARTZ_BASE_URL = 'https://raw.githubusercontent.com/jkf87/jkf87.github.io/main/content'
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


def graph_get(api_base: str, endpoint: str, params: dict) -> dict:
    url = f'{api_base}{endpoint}?{parse.urlencode(params)}'
    req = request.Request(url, method='GET')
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


def wait_for_media_finished(
    api_base: str,
    access_token: str,
    creation_id: str,
    timeout_seconds: float = 120.0,
    interval_seconds: float = 4.0,
) -> dict:
    deadline = time.time() + timeout_seconds
    last = None
    while time.time() < deadline:
        last = graph_get(api_base, f'/{creation_id}', {
            'fields': 'status,error_message',
            'access_token': access_token,
        })
        status = last.get('status')
        if status == 'FINISHED':
            return last
        if status in {'ERROR', 'EXPIRED'}:
            raise RuntimeError(f'Media container {creation_id} failed: {json.dumps(last, ensure_ascii=False)}')
        time.sleep(interval_seconds)
    raise RuntimeError(f'Media container {creation_id} did not finish before timeout. Last status: {json.dumps(last, ensure_ascii=False)}')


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


def slug_from_url(url: str) -> str:
    path = parse.urlparse(url).path.strip('/')
    return Path(path).stem or 'threads-image'


def absolutize_url(base_url: str, maybe_url: str) -> str:
    return parse.urljoin(base_url, html.unescape(maybe_url.strip()))


def extract_blog_image_url(blog_url: str) -> tuple[str | None, dict | None]:
    req = request.Request(blog_url, headers={'User-Agent': 'Mozilla/5.0'})
    with request.urlopen(req, timeout=60) as resp:
        body = resp.read().decode('utf-8', errors='replace')

    candidates: list[tuple[str, str]] = []
    for prop in ('og:image', 'twitter:image'):
        match = re.search(
            rf'<meta[^>]+(?:property|name)=["\']{re.escape(prop)}["\'][^>]+content=["\']([^"\']+)["\']',
            body,
            re.I,
        )
        if match:
            candidates.append((prop, match.group(1)))

    for match in re.finditer(r'<img[^>]+src=["\']([^"\']+)["\']', body, re.I):
        src = match.group(1)
        if src.startswith('data:'):
            continue
        candidates.append(('body-img', src))

    # Prefer real article/body images over generated OG cards when available.
    candidates.sort(key=lambda item: 0 if item[0] == 'body-img' and '/images/' in item[1] else 1)
    if not candidates:
        return None, None

    source, url = candidates[0]
    return absolutize_url(blog_url, url), {'source': source, 'blogUrl': blog_url}


def git_remote_owner_repo(repo: Path) -> tuple[str, str] | None:
    result = subprocess.run(['git', '-C', str(repo), 'remote', 'get-url', 'origin'], capture_output=True, text=True, check=False)
    if result.returncode != 0:
        return None
    remote = result.stdout.strip()
    match = re.search(r'github\.com[:/]([^/]+)/([^/.]+)(?:\.git)?$', remote)
    if not match:
        return None
    return match.group(1), match.group(2)


def upload_local_to_quartz(file_path: Path, repo: Path, slug: str, filename: str | None = None) -> tuple[str, dict]:
    if not repo.exists():
        raise RuntimeError(f'Quartz repo not found: {repo}')
    source = file_path.expanduser().resolve()
    if not source.exists():
        raise RuntimeError(f'Local image not found: {source}')
    safe_slug = re.sub(r'[^A-Za-z0-9._-]+', '-', slug).strip('-') or 'threads-image'
    safe_name = re.sub(r'[^A-Za-z0-9._-]+', '-', filename or source.name).strip('-') or source.name
    rel = Path('content/images') / safe_slug / safe_name
    dest = repo / rel
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, dest)

    subprocess.run(['git', '-C', str(repo), 'add', str(rel)], check=True)
    commit = subprocess.run(
        ['git', '-C', str(repo), 'commit', '-m', f'Add Threads image for {safe_slug}'],
        capture_output=True,
        text=True,
        check=False,
    )
    if commit.returncode != 0 and 'nothing to commit' not in (commit.stdout + commit.stderr).lower():
        raise RuntimeError(f'git commit failed: {commit.stderr.strip() or commit.stdout.strip()}')
    subprocess.run(['git', '-C', str(repo), 'push', 'origin', 'main'], check=True)

    owner_repo = git_remote_owner_repo(repo)
    if owner_repo:
        owner, repo_name = owner_repo
        hosted = f'https://raw.githubusercontent.com/{owner}/{repo_name}/main/{parse.quote(str(rel))}'
    else:
        hosted = f'{DEFAULT_QUARTZ_BASE_URL}/{parse.quote(str(rel))}'
    return hosted, {'source': str(source), 'hosted': hosted, 'strategy': 'quartz-github', 'repo': str(repo), 'path': str(rel)}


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


def normalize_image_url(
    image_url: str | None,
    force_rehost: bool = False,
    quartz_repo: Path | None = None,
    quartz_slug: str | None = None,
    quartz_filename: str | None = None,
) -> tuple[str | None, dict | None]:
    if not image_url:
        return None, None

    if not is_url(image_url):
        repo = quartz_repo or DEFAULT_QUARTZ_REPO
        slug = quartz_slug or 'threads-image'
        return upload_local_to_quartz(Path(image_url), repo, slug, quartz_filename)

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
    parser.add_argument('--blog-url', help='Optional blog/article URL. If no --image-url is given, extract the first body image or OG image.')
    parser.add_argument('--image-url', help='Optional public image URL for the first/root post')
    parser.add_argument('--prefer-blog-image', action='store_true', help='Use the blog image even when --image-url is also provided')
    parser.add_argument('--rehost-image', action='store_true', help='Download the image and rehost it to catbox before publishing')
    parser.add_argument('--quartz-repo', type=Path, default=DEFAULT_QUARTZ_REPO, help='Quartz/GitHub Pages repo used to host local images')
    parser.add_argument('--quartz-slug', help='Slug folder under content/images for local image uploads')
    parser.add_argument('--quartz-filename', help='Destination filename for a local image uploaded to Quartz')
    parser.add_argument('--media-timeout-seconds', type=float, default=120.0, help='Wait timeout for image media containers before publishing')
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

    image_url = args.image_url
    image_meta = None
    if args.blog_url and (args.prefer_blog_image or not image_url):
        image_url, image_meta = extract_blog_image_url(args.blog_url)
    if args.blog_url and not args.quartz_slug:
        args.quartz_slug = slug_from_url(args.blog_url)

    if args.dry_run and image_url and not is_url(image_url):
        normalized_image_url, normalized_image_meta = image_url, {'strategy': 'quartz-github', 'dryRun': True, 'repo': str(args.quartz_repo), 'slug': args.quartz_slug}
    else:
        normalized_image_url, normalized_image_meta = normalize_image_url(
            image_url,
            force_rehost=args.rehost_image,
            quartz_repo=args.quartz_repo,
            quartz_slug=args.quartz_slug,
            quartz_filename=args.quartz_filename,
        )
    image_url = normalized_image_url
    image_meta = normalized_image_meta or image_meta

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
    if image_url:
        media_status = wait_for_media_finished(api_base, access_token, main_create['id'], timeout_seconds=args.media_timeout_seconds)
        out.append({'step': 'main.media_status', 'id': main_create['id'], **media_status})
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
