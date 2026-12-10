#!/usr/bin/env python3
"""にほんご Easy Reading: 挿し絵のない話に、Gemini API で挿し絵を描いて保存する。

    GEMINI_API_KEY=... python3 tools/illustrate.py [--max 12] [--redo ID ...] [--dry]

- 対象は data.json の「まるごと12課まで」の話（g == 'k'）で、img/<id>.webp がまだないもの
- 場面は tools/scenes.json の英語の説明。なければ題とテーマから作る（落ちが絵に出ないよう、なるべく scenes.json に書く）
- 絵のスタイルは STYLE で全部の話に共通
- 描いた絵は 960x540 の WebP にして img/ に置き、img/index.js（window.IMGS）を作り直す
- 1回に描く枚数は --max まで（費用の上限。既定 12 枚）
"""
import base64, io, json, os, sys, time, urllib.request, urllib.error, argparse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
IMG = os.path.join(ROOT, 'img')
STYLE = ("Soft watercolor children's picture-book illustration, warm pastel colors, gentle hand-drawn lines, "
         "simple uncluttered composition, wide landscape format. Absolutely no text, letters, numbers or signs with writing anywhere in the image. ")
# 上から順にためす。最初に成功したモデルを使う（モデルの名前は変わることがあるので、環境変数 IMG_MODEL で先頭に足せる）
PREFER = ['gemini-2.5-flash-image', 'gemini-3.1-flash-lite-image', 'gemini-3.1-flash-image', 'imagen-4.0-fast-generate-001']
MODELS = [m for m in [os.environ.get('IMG_MODEL')] + PREFER if m]


def image_models(key):
    # このキーで使える、画像を作れそうなモデルの名前（安そうな順）
    names, tok = [], ''
    while True:
        req = urllib.request.Request(API.rstrip('/') + '?pageSize=200' + ('&pageToken=' + tok if tok else ''), headers={'x-goog-api-key': key})
        j = json.load(urllib.request.urlopen(req, timeout=60))
        for m in j.get('models', []):
            n = m['name'].split('/')[-1]
            if 'image' in n and 'generateContent' in m.get('supportedGenerationMethods', []) or n.startswith('imagen'):
                names.append(n)
        tok = j.get('nextPageToken')
        if not tok: break
    rank = lambda n: (0 if 'lite' in n else 1 if 'flash' in n else 2, 'preview' in n, n)
    return sorted(set(names), key=rank)
API = 'https://generativelanguage.googleapis.com/v1beta/models/'


def sid(s):
    return f"{s['l']}-{s['g']}-{s['n']}".lower()


def post(url, body, key):
    req = urllib.request.Request(url, data=json.dumps(body).encode(), method='POST',
                                 headers={'x-goog-api-key': key, 'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=180) as r:
        return json.load(r)


def draw(prompt, key, model):
    if model.startswith('imagen'):
        j = post(API + model + ':predict', {'instances': [{'prompt': prompt}], 'parameters': {'sampleCount': 1, 'aspectRatio': '16:9'}}, key)
        return base64.b64decode(j['predictions'][0]['bytesBase64Encoded'])
    j = post(API + model + ':generateContent', {
        'contents': [{'parts': [{'text': prompt}]}],
        'generationConfig': {'responseModalities': ['IMAGE'], 'imageConfig': {'aspectRatio': '16:9'}}}, key)
    for c in j.get('candidates', []):
        for p in c.get('content', {}).get('parts', []):
            d = p.get('inlineData') or p.get('inline_data')
            if d and d.get('data'):
                return base64.b64decode(d['data'])
    raise RuntimeError('画像が返ってこない: ' + json.dumps(j)[:300])


def to_webp(raw, path):
    from PIL import Image
    im = Image.open(io.BytesIO(raw)).convert('RGB')
    w, h = im.size  # 16:9 にそろえて切り、960x540 に縮める
    tw, th = (w, round(w * 9 / 16)) if w * 9 / 16 <= h else (round(h * 16 / 9), h)
    im = im.crop(((w - tw) // 2, (h - th) // 2, (w - tw) // 2 + tw, (h - th) // 2 + th)).resize((960, 540), Image.LANCZOS)
    im.save(path, 'WEBP', quality=80, method=6)


def write_index():
    ids = sorted(f[:-5] for f in os.listdir(IMG) if f.endswith('.webp'))
    with open(os.path.join(IMG, 'index.js'), 'w', encoding='utf-8') as f:
        f.write('// 自動生成（tools/illustrate.py）。挿し絵のある話の id\nwindow.IMGS=' + json.dumps(ids) + ';\n')
    return ids


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--max', type=int, default=12)
    ap.add_argument('--redo', nargs='*', default=[])
    ap.add_argument('--dry', action='store_true')
    a = ap.parse_args()
    os.makedirs(IMG, exist_ok=True)
    data = json.load(open(os.path.join(ROOT, 'data.json'), encoding='utf-8'))
    scenes = json.load(open(os.path.join(ROOT, 'tools', 'scenes.json'), encoding='utf-8'))
    todo = [s for s in data['S'] if s['g'] == 'k' and (sid(s) in a.redo or not os.path.exists(os.path.join(IMG, sid(s) + '.webp')))]
    # 新しい話から先に描く
    todo.sort(key=lambda s: (s.get('st') != 'new', sid(s)))
    todo = todo[:a.max]
    key = os.environ.get('GEMINI_API_KEY', '')
    if not todo:
        print(json.dumps({'drawn': [], 'note': '挿し絵のない話はない'}, ensure_ascii=False)); write_index(); return
    if a.dry:
        for s in todo: print(sid(s), '|', STYLE + scenes.get(sid(s), ''))
        return
    if not key:
        sys.exit('GEMINI_API_KEY がない')
    global MODELS
    try:
        avail = image_models(key)
        print('使える画像モデル:', avail, file=sys.stderr)
        MODELS = [m for m in MODELS if m in avail] + [m for m in avail if m not in MODELS]
    except Exception as e:
        print('モデル一覧を取れない:', e, file=sys.stderr)
    drawn, failed, model = [], [], None
    for s in todo:
        k = sid(s)
        scene = scenes.get(k) or f"A gentle scene from a short story for beginner learners of Japanese. Theme: {s.get('th', '')}. Title: {s['t']}. Do not show the ending."
        errs = []
        for m in ([model] if model else MODELS):
            try:
                to_webp(draw(STYLE + scene, key, m), os.path.join(IMG, k + '.webp'))
                model = m; drawn.append(k); errs = []; break
            except urllib.error.HTTPError as e:
                errs.append(f'{m}: HTTP {e.code} {e.read()[:300]!r}')
            except Exception as e:
                errs.append(f'{m}: {e}')
            print(errs[-1], file=sys.stderr)
        err = ' / '.join(errs)
        if err:
            failed.append({'id': k, 'error': err[:600]})
            if not drawn and len(failed) >= 2:
                break  # 最初から2回続けて失敗したら、キーかモデルの問題なので止める
        time.sleep(2)
    write_index()
    print(json.dumps({'model': model, 'drawn': drawn, 'failed': failed}, ensure_ascii=False))
    if failed and not drawn:
        sys.exit(1)


if __name__ == '__main__':
    main()

