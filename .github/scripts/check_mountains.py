#!/usr/bin/env python3
"""Read-only publication audit. Run: python3 -B .github/scripts/check_mountains.py

Uses only the standard library; reads the checked-out, LFS-smudged files.
Checks this series' publication resources and links without requesting live sites.
"""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
import struct
import subprocess
import sys
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[2]
SERIES = ROOT / 'series/mountains'
BASELINE = ROOT / '.github/checks/mountains.json'
# One balanced parenthesis pair supports Commons file names as well as Chinese titles.
LINK = re.compile(r'(!?)\[([^\]\n]*)\]\(([^()\s]*(?:\([^()\s]*\)[^()\s]*)*)\)')
IDENTITY_FIELDS = {'type', 'status', 'routeId', 'sourceId', 'seriesId', 'chapter',
                   'firstPublished', 'url'}
REFERENCES = '## 参考资料与图像署名\n'


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(data):
    return sha256(data).hexdigest()


def dimensions(data):
    """Read original PNG/JPEG dimensions without a decoder dependency."""
    if data.startswith(b'\x89PNG\r\n\x1a\n'):
        require(data[12:16] == b'IHDR', 'PNG missing IHDR')
        return list(struct.unpack('>II', data[16:24]))
    require(data.startswith(b'\xff\xd8'), 'not a PNG or JPEG (possibly an LFS pointer)')
    pos = 2
    while pos < len(data):
        require(data[pos] == 255, 'invalid JPEG segment')
        while pos < len(data) and data[pos] == 255:
            pos += 1
        require(pos < len(data), 'truncated JPEG marker')
        marker = data[pos]
        pos += 1
        require(marker != 0xD9, 'JPEG ended before frame dimensions')
        # TEM and restart markers stand alone: no following segment length.
        if marker == 0x01 or 0xD0 <= marker <= 0xD7:
            continue
        require(marker not in (0x00, 0xD8), 'invalid JPEG marker')
        require(pos + 2 <= len(data), 'truncated JPEG segment length')
        size = int.from_bytes(data[pos:pos + 2], 'big')
        require(size >= 2 and pos + size <= len(data), 'invalid JPEG segment length')
        if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7,
                      0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
            require(size >= 8, 'invalid JPEG frame length')
            h, w = struct.unpack('>HH', data[pos + 3:pos + 7])
            return [w, h]
        require(marker != 0xDA, 'JPEG has no frame dimensions before scan')
        pos += size
    raise ValueError('JPEG missing frame dimensions')


def local_target(article, url):
    target = (article.parent / unquote(urlsplit(url).path)).resolve()
    require(target.is_relative_to(ROOT), f'link escapes repository: {url}')
    require(target.is_file(), f'missing local target: {url}')
    return target


def manuscript_contract(text):
    """Identity, ordered figures/captions and link occurrences; prose stays editable."""
    require(text.startswith('---\n') and '\n---\n' in text[4:], 'missing frontmatter')
    frontmatter, body = text[4:].split('\n---\n', 1)
    fields = {}
    for line in frontmatter.splitlines():
        key, sep, value = line.partition(':')
        if key in IDENTITY_FIELDS:
            require(sep and key not in fields, f'duplicate/invalid identity field: {key}')
            value = value.strip()
            if value.startswith(('"', "'")):
                require(len(value) >= 2 and value[-1] == value[0],
                        f'unclosed identity field quote: {key}')
                value = value[1:-1]
            fields[key] = value
    titles = [line[2:] for line in body.splitlines() if line.startswith('# ')]
    require(len(titles) == 1, 'expected one manuscript title')
    figures = []
    lines = body.splitlines()
    for n, line in enumerate(lines):
        matches = [m for m in LINK.finditer(line) if m[1]]
        if matches:
            standalone = LINK.fullmatch(line) is not None
            cells = line.strip('|').split('|')
            table = line.startswith('|') and line.endswith('|') and all(
                (m := LINK.fullmatch(cell.strip())) and m[1] for cell in cells)
            require(standalone or table, 'images must be standalone or in an image table row')
            # A table caption follows the row after its closing blank line.
            caption_line = n + 1 if standalone else n + 2
            require(standalone or (n + 1 < len(lines) and not lines[n + 1]),
                    f'table caption needs a paragraph break at line {n + 1}')
            require(caption_line < len(lines) and lines[caption_line].startswith('*')
                    and lines[caption_line].endswith('*'), f'detached caption at line {n + 1}')
            caption = lines[caption_line]
            require('https://' in caption or 'http://' in caption,
                    f'missing image credit link at line {n + 1}')
            for match in matches:
                figures.append({'url': match[3], 'alt': match[2], 'caption': caption,
                                'layout': 'standalone' if standalone else 'table'})
    # Hash only the figure structure, not surrounding manuscript prose.
    figure_data = json.dumps(figures, ensure_ascii=False, sort_keys=True,
                             separators=(',', ':')).encode()
    require(body.count(REFERENCES) == 1, 'reference section boundary changed')
    return {'identity': fields, 'title': titles[0],
            'figures': [f['url'] for f in figures], 'figure_details_sha256': digest(figure_data),
            'links': dict(sorted(Counter(m[3] for m in LINK.finditer(text) if not m[1]).items())),
            'references_sha256': digest(body.split(REFERENCES, 1)[1].encode())}


def main():
    baseline = json.loads(BASELINE.read_text())
    articles = sorted(SERIES.rglob('*.md'))
    expected_articles = baseline['articles']
    require({p.relative_to(ROOT).as_posix() for p in articles} == set(expected_articles),
            'expected exactly four canonical author manuscripts')
    images = {p.relative_to(ROOT).as_posix(): p for p in SERIES.rglob('*')
              if p.is_file() and p.suffix != '.md'}
    expected_images = {r['path']: r for r in baseline['images']}
    require(set(images) == set(expected_images), 'image inventory differs (missing or extra files)')
    used = Counter()
    cross_repo_urls = set()
    all_text = ''
    readme = ROOT / 'README.md'
    for p in articles + [readme]:
        text = p.read_text()
        if p == readme:
            text = '\n'.join(line for line in text.splitlines()
                             if any(f']({rel})' in line for rel in expected_articles))
        require(not re.search(r'/Users/|file://|localhost|127\.0\.0\.1|data:image|\[\[', text),
                f'private/local/embedded link in {p.relative_to(ROOT)}')
        all_text += text
        for m in LINK.finditer(text):
            is_image, label, url = m.groups()
            parsed = urlsplit(url)
            require(bool(label.strip()), f'empty link/image text in {p.name}')
            if parsed.scheme:
                require(not is_image, f'image must be relative: {url}')
                require(parsed.scheme in ('http', 'https') and bool(parsed.netloc),
                        f'invalid public URL: {url}')
                if parsed.netloc in ('github.com', 'raw.githubusercontent.com') and '/LoveDaisy/Altiora/' in url:
                    cross_repo_urls.add(url)
                continue
            require(not parsed.netloc and not url.startswith('/'), f'absolute local URL: {url}')
            target = local_target(p, url)
            if is_image:
                rel = target.relative_to(ROOT).as_posix()
                require(rel in expected_images, f'undeclared image: {url}')
                used[rel] += 1
        if p == readme:
            continue
        actual = manuscript_contract(text)
        expected = expected_articles[p.relative_to(ROOT).as_posix()]
        for field in ('identity', 'title', 'figures', 'figure_details_sha256', 'links',
                      'references_sha256'):
            require(actual[field] == expected[field], f'manuscript {field} changed: {p.name}')
    require(set(used) == set(images), 'unreferenced image in publication tree')
    hashes = []
    for rel, p in images.items():
        data = p.read_bytes()
        require(not data.startswith(b'version https://git-lfs.github.com/spec/v1'),
                f'LFS pointer instead of original image: {rel}; run git lfs pull')
        r = expected_images[rel]
        require(len(data) == r['bytes'] and digest(data) == r['sha256'], f'image bytes changed: {rel}')
        require(dimensions(data) == r['dimensions'], f'image dimensions changed: {rel}')
        require(all(r.get(k) for k in ('author', 'license', 'license_url', 'source_page_url')),
                f'image provenance incomplete: {rel}')
        require(r['source_page_url'] in all_text, f'image source citation missing: {rel}')
        require(r['license_url'].rstrip('/') in all_text, f'image license citation missing: {rel}')
        hashes.append(r['sha256'])
    require(len(hashes) == len(set(hashes)), 'duplicate image files; reference first occurrence relatively')
    # Git attributes are checked against actual publication resources, not merely file extensions.
    attrs = subprocess.run(['git', 'check-attr', '--stdin', 'filter'], cwd=ROOT,
                           input='\n'.join(images) + '\n', text=True, capture_output=True, check=True)
    require(len(attrs.stdout.splitlines()) == len(images)
            and all(line.endswith(': filter: lfs') for line in attrs.stdout.splitlines()),
            'all publication raster images must use Git LFS')
    require(cross_repo_urls == set(baseline['research_links']),
            'research links differ from the main-branch path contract')
    for url in baseline['reader_urls']:
        require(url in all_text, f'missing reader entry point: {url}')
    for rel in expected_articles:
        require(f']({rel})' in readme.read_text(), f'README index missing: {rel}')
    closing_article = ROOT / baseline['closing']['article']
    text = closing_article.read_text()
    start, end = baseline['closing']['start'], baseline['closing']['end']
    require(text.count(start) == 1 and text.count(end) == 1, 'closing boundaries changed')
    closing = text.split(start, 1)[1].split(end, 1)[0]
    require(digest(closing.encode()) == baseline['closing']['sha256'], 'approved closing differs')
    print(f'PASS: {len(articles)} manuscript identities; {len(images)} original LFS images; '
          f'{sum(used.values())} resolved image references; approved closing; '
          f'{len(cross_repo_urls)} research targets; reader links and README.')
    print('Offline integrity check; does not check live endpoints or site rendering.')


if __name__ == '__main__':
    try:
        main()
    except (ValueError, OSError, KeyError, IndexError, struct.error, subprocess.CalledProcessError) as exc:
        print(f'FAIL: {exc}', file=sys.stderr)
        sys.exit(1)
