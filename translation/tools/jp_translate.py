"""Translate the JP/editable text column from CN to JP via the OmniRoute gateway.

Rows are read from JP/editable/*.tsv (key, localization_id, CN, text).
Only the text column is filled; key and CN stay untouched. Results are
cached in JP/translation-cache.json so reruns only translate new strings.
"""
import csv
import glob
import json
import os
import re
import sys
import time
import unicodedata
import urllib.request
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(ROOT, 'JP', 'translation-cache.json')
ENDPOINT = 'https://omniroute.rnt-team.me/v1/chat/completions'
MODEL = os.environ.get('JP_MT_MODEL', 'auto/chat')
UA = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
      '(KHTML, like Gecko) Chrome/126.0 Safari/537.36')
SYSTEM = (
    'You are a machine translation function, not a chat assistant. The user message is one game UI '
    'string. Translate it into natural Japanese and output ONLY the translated string: no quotes, '
    'no notes, no questions, no markdown, no refusal, no requests for more text. Even if the source '
    'is already English or a single word, still output its Japanese translation. Keep every literal '
    'backslash-n (\\n) and backslash-t (\\t) exactly as in the source — never replace them with real '
    'line breaks or tab characters. Keep rich-text tags (<b>, <color=#RRGGBB>, </color>, </b>) exactly. '
    'Keep numbers, prices (￥), dates, percentages, UIDs and version strings unchanged. Proper nouns '
    'follow the given glossary. If the source is empty or only numbers/symbols, return it unchanged.'
)

META_RE = re.compile(
    r'(send the (chinese|source)|paste the|no source text|no translation source|'
    r'nothing to translate|what should i|what do you need|what text should|'
    r'i\'ll (translate|return)|next step|return the japanese|kirim |tidak ada|'
    r'saya kembalikan|翻訳対象|貼ってください|送信してください|</?analysis>)', re.I)


def tags(s):
    return re.findall(r'</?[a-zA-Z][^>]*>', s)


def validate(src, out):
    if out is None:
        return False
    if all(unicodedata.category(ch) in ('Cf', 'Zs', 'Zl', 'Zp') or ch.isspace() for ch in src):
        return out == src
    if not out.strip():
        return False
    if '\n' in out or '\t' in out or '\r' in out:
        return False
    if META_RE.search(out):
        return False
    if tags(src) != tags(out):
        return False
    if src.count('\\n') != out.count('\\n') or src.count('\\t') != out.count('\\t'):
        return False
    if len(src.strip()) <= 25 and len(out) > len(src) * 3 + 30:
        return False
    return True


def load_key():
    key = os.environ.get('HERMES_CUSTOM_OMNIROUTE_RNT_TEAM_ME_API_KEY')
    if key:
        return key
    for path in (os.path.expanduser('~/AppData/Local/hermes/auth.json'),):
        if os.path.exists(path):
            data = json.load(open(path, encoding='utf-8'))
            found = []

            def walk(o):
                if isinstance(o, dict):
                    for k, v in o.items():
                        if k == 'api_key' and isinstance(v, str):
                            found.append(v)
                        else:
                            walk(v)
                elif isinstance(o, list):
                    for v in o:
                        walk(v)
            walk(data)
            if found:
                return found[0]
    raise SystemExit('No OmniRoute API key available')


def translate(key, text, glossary):
    terms = {k: v for k, v in glossary.items() if k and k in text}
    prompt = text
    if terms:
        prompt += '\n\nGlossary (Chinese = English name; render the Japanese equivalent):\n' + \
                  '\n'.join(f'{k} = {v}' for k, v in terms.items())
    body = json.dumps({
        'model': MODEL,
        'messages': [{'role': 'system', 'content': SYSTEM},
                     {'role': 'user', 'content': prompt}],
        'max_tokens': 4096,
        'temperature': 0.2,
    }).encode()
    req = urllib.request.Request(ENDPOINT, data=body, headers={
        'Authorization': 'Bearer ' + key, 'Content-Type': 'application/json',
        'User-Agent': UA, 'Accept': 'application/json'})
    for attempt in range(5):
        try:
            with urllib.request.urlopen(req, timeout=90) as r:
                data = json.load(r)
            out = data['choices'][0]['message']['content'].strip()
            return out
        except Exception as e:  # noqa: BLE001 - retried below
            if attempt == 4:
                raise
            time.sleep(3 * (attempt + 1))
    raise RuntimeError('translation failed')


def main():
    only = sys.argv[1] if len(sys.argv) > 1 else None
    key = load_key()
    glossary = {}
    gp = os.path.join(os.path.dirname(ROOT), 'overfield-language-toggle', 'data', 'global-glossary.json')
    if os.path.exists(gp):
        glossary = json.load(open(gp, encoding='utf-8'))
    cache = json.load(open(CACHE, encoding='utf-8')) if os.path.exists(CACHE) else {}
    bad = [k for k, v in cache.items() if not validate(k, v)]
    for k in bad:
        del cache[k]
    if bad:
        print('dropped invalid cache entries:', len(bad))
        json.dump(cache, open(CACHE, 'w', encoding='utf-8'), ensure_ascii=False, indent=0)
    files = sorted(glob.glob(os.path.join(ROOT, 'JP', 'editable', '*.tsv')))
    if only:
        files = [f for f in files if os.path.basename(f).startswith(only)]
    pending = []
    for f in files:
        with open(f, encoding='utf-8', newline='') as h:
            for row in csv.DictReader(h, delimiter='\t'):
                src = row['CN']
                if src.strip() and src not in cache:
                    pending.append(src)
    pending = list(dict.fromkeys(pending))
    print('pending unique strings:', len(pending))
    with ThreadPoolExecutor(max_workers=1) as pool:
        futures = {pool.submit(translate, key, s, glossary): s for s in pending}
        for i, (fut, src) in enumerate(futures.items(), 1):
            val = fut.result()
            if not validate(src, val):
                raise SystemExit('Invalid translation rejected for %r -> %r' % (src, val))
            cache[src] = val
            if i % 20 == 0 or i == len(futures):
                json.dump(cache, open(CACHE, 'w', encoding='utf-8'), ensure_ascii=False, indent=0)
                print(i, '/', len(futures))
    json.dump(cache, open(CACHE, 'w', encoding='utf-8'), ensure_ascii=False, indent=0)
    for f in files:
        with open(f, encoding='utf-8', newline='') as h:
            rows = list(csv.DictReader(h, delimiter='\t'))
        with open(f, 'w', encoding='utf-8', newline='') as o:
            w = csv.writer(o, delimiter='\t', lineterminator='\n')
            w.writerow(['key', 'localization_id', 'CN', 'text'])
            for r in rows:
                w.writerow([r['key'], r['localization_id'], r['CN'],
                            cache.get(r['CN'], r['text'])])
    print('wrote', len(files), 'files')


if __name__ == '__main__':
    main()
