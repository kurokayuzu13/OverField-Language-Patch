"""Batch CN->KO translation: several UI strings per request, validated one by one.

Falls back to the single-string path from translate_ko for any batch that does
not parse or whose items fail validation.
"""
import json
import os
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import translate_ko as single

ROOT = Path(__file__).resolve().parent
CACHE = ROOT / 'KO' / 'translation-cache.json'
ED = ROOT / 'KO' / 'editable'
BATCH = 8
WORKERS = 4

PROMPT = """Translate each numbered Chinese game UI line into Korean.
Answer with exactly {n} lines, each starting with the same number and a dot, and nothing else.
Keep literal \\n and \\t sequences, <b> and <color=#RRGGBB> tags, numbers, prices and dates unchanged.
Do not merge lines. Do not explain. Korean output only.

{body}
"""

LINE_RE = re.compile(r'^\s*(\d+)\s*[.)]\s?(.*)$')


def parse_lines(text, n):
    out = {}
    for line in text.splitlines():
        m = LINE_RE.match(line)
        if m:
            index = int(m.group(1))
            if 1 <= index <= n and index not in out:
                out[index] = m.group(2).strip()
    return out


def batch_request(key, items):
    body = '\n'.join(f'{i}. {text}' for i, text in enumerate(items, 1))
    prompt = PROMPT.format(n=len(items), body=body)
    payload = json.dumps({
        'model': single.MODEL,
        'messages': [{'role': 'user', 'content': prompt}],
        'max_tokens': 4096, 'temperature': 0.2,
    }).encode()
    import urllib.request
    req = urllib.request.Request(single.ENDPOINT, data=payload, headers={
        'Authorization': 'Bearer ' + key, 'Content-Type': 'application/json',
        'User-Agent': single.UA, 'Accept': 'application/json'})
    for attempt in range(2):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                data = json.load(r)
            return data['choices'][0]['message']['content']
        except Exception:  # noqa: BLE001
            if attempt == 1:
                raise
            time.sleep(3 * (attempt + 1))
    return ''


def main():
    key = single.load_key()
    glossary = json.loads((ROOT.parent / 'overfield-language-toggle' / 'data' / 'global-glossary.json')
                          .read_text(encoding='utf-8'))
    cache = json.loads(CACHE.read_text(encoding='utf-8')) if CACHE.exists() else {}
    pending, seen = [], set()
    for tsv in sorted(ED.glob('*.tsv')):
        import csv
        with open(tsv, encoding='utf-8', newline='') as h:
            for row in csv.DictReader(h, delimiter='\t'):
                src = row['CN']
                if src.strip() and src not in cache and src not in seen:
                    seen.add(src)
                    pending.append(src)
    print('pending', len(pending), flush=True)
    batches = [pending[i:i + BATCH] for i in range(0, len(pending), BATCH)]
    saved = {'ok': 0, 'fallback': 0}

    def run(batch):
        done = {}
        try:
            raw = batch_request(key, batch)
            parsed = parse_lines(raw, len(batch))
        except Exception:  # noqa: BLE001
            parsed = {}
        for i, src in enumerate(batch, 1):
            cand = parsed.get(i)
            if cand is not None and single.validate(src, cand):
                done[src] = cand
        for src in batch:
            if src in done:
                continue
            try:
                out = single.translate(key, src, glossary)
            except Exception:  # noqa: BLE001
                continue
            if single.validate(src, out):
                done[src] = out
                saved['fallback'] += 1
        saved['ok'] += len(done)
        return done

    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        futures = {pool.submit(run, batch): i for i, batch in enumerate(batches, 1)}
        for n, future in enumerate(as_completed(futures), 1):
            try:
                done = future.result()
            except Exception:  # noqa: BLE001
                done = {}
            cache.update(done)
            CACHE.write_text(json.dumps(cache, ensure_ascii=False, indent=0), encoding='utf-8')
            if n % 3 == 0 or n == len(batches):
                print('batch', n, '/', len(batches), 'cache', len(cache), flush=True)
    print('done: cached', len(cache), 'single-fallback', saved['fallback'])
    # write tables
    import csv
    for tsv in sorted(ED.glob('*.tsv')):
        with open(tsv, encoding='utf-8', newline='') as h:
            rows = list(csv.DictReader(h, delimiter='\t'))
        with open(tsv, 'w', encoding='utf-8', newline='') as o:
            w = csv.writer(o, delimiter='\t', lineterminator='\n')
            w.writerow(['key', 'localization_id', 'CN', 'text'])
            for r in rows:
                w.writerow([r['key'], r['localization_id'], r['CN'], cache.get(r['CN'], r['text'])])
    print('tables written')


if __name__ == '__main__':
    main()