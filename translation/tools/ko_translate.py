"""Translate the Korean editable tables from CN to KO via the OmniRoute gateway.

Same contract as translate_jp.py: only the text column is filled, the CN column
is the source of truth, and every produced string must pass validate() before it
is written into the cache.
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
CACHE = os.path.join(ROOT, 'KO', 'translation-cache.json')
ENDPOINT = 'https://omniroute.rnt-team.me/v1/chat/completions'
MODEL = os.environ.get('KO_MT_MODEL', 'auto/chat')
UA = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
      '(KHTML, like Gecko) Chrome/126.0 Safari/537.36')
SYSTEM = (
    'You are a machine translation function, not a chat assistant. The user message is one game UI '
    'string from a fantasy RPG. Translate it into natural Korean and output ONLY the translated '
    'string: no quotes, no notes, no questions, no markdown, no romanisation, no refusal, no '
    'requests for more text. Even if the source is already English or a single word, still output '
    'its Korean translation. Keep every literal backslash-n (\\n) and backslash-t (\\t) exactly as '
    'in the source - never replace them with real line breaks or tab characters. Keep rich-text tags '
    '(<b>, <color=#RRGGBB>, </color>, </b>) exactly. Keep numbers, prices (won sign), dates, '
    'percentages, UIDs and version strings unchanged. Proper nouns follow the given glossary. If the '
    'source is empty or only numbers/symbols, return it unchanged.'
)

META_RE = re.compile(
    r'(send the (chinese|source)|paste the|no source text|no korean|no translation source|'
    r'nothing to translate|what should i|what do you need|what text should|'
    r"i'll (translate|return)|next step|return the korean|kirim |tidak ada|"
    r'saya kembalikan|번역할|붙여|보내\s*주|</?analysis>)', re.I)


def tags(s):
    return re.findall(r'</?[a-zA-Z][^>]*>', s)


def invisible_only(s):
    return all(unicodedata.category(ch) in ('Cf', 'Zs', 'Zl', 'Zp') or ch.isspace() for ch in s)


def validate(src, out):
    if out is None:
        return False
    if invisible_only(src):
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
    raise SystemExit('No OmniRoute API key available')


def translate(key, text, glossary):
    terms = {k: v for k, v in glossary.items() if k and k in text}
    prompt = text
    if terms:
        prompt += ('\n\nGlossary (Chinese = English name; render the Korean equivalent):\n'
                   + '\n'.join(f'{k} = {v}' for k, v in terms.items()))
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
            return data['choices'][0]['message']['content'].strip()
        except Exception:  # noqa: BLE001 - retried below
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
    drop = [k for k, v in cache.items() if not validate(k, v)]
    for k in drop:
        del cache[k]
    if drop:
        print('dropped invalid cache entries:', len(drop))
        json.dump(cache, open(CACHE, 'w', encoding='utf-8'), ensure_ascii=False, indent=0)
    files = sorted(glob.glob(os.path.join(ROOT, 'KO', 'editable', '*.tsv')))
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
    print('pending unique strings:', len(pending), flush=True)
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = {pool.submit(translate, key, s, glossary): s for s in pending}
        for i, (fut, src) in enumerate(futures.items(), 1):
            val = fut.result()
            if not validate(src, val):
                print('REJECT', repr(src)[:60], '->', repr(val)[:80], flush=True)
                continue
            cache[src] = val
            if i % 20 == 0 or i == len(futures):
                json.dump(cache, open(CACHE, 'w', encoding='utf-8'), ensure_ascii=False, indent=0)
                print(i, '/', len(futures), flush=True)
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
    print('wrote', len(files), 'files, cache', len(cache))


if __name__ == '__main__':
    main()