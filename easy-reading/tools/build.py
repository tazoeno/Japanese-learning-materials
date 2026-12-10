#!/usr/bin/env python3
"""にほんご Easy Reading（まるごと12課まで）: 物語の原稿を検査して data.json に入れる。

使い方:
  python3 tools/build.py stories/2026-12-10            # その週の原稿を検査して data.json に入れる
  python3 tools/build.py --check stories/2026-12-10    # 検査だけ（data.json は変えない）

原稿の書き方は tools/WEEKLY.md を参照。
検査でエラーが出たら、原稿を直してもう一度実行する。エラーがあるうちは data.json は変わらない。
"""
import json, re, sys, os, glob, datetime

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DATA = os.path.join(ROOT, 'data.json')
RULES = json.load(open(os.path.join(HERE, 'rules.json'), encoding='utf-8'))
GLOSS = json.load(open(os.path.join(HERE, 'glossary.json'), encoding='utf-8'))
COUNTER = {'じかん': 'hour(s)', 'さい': 'years old', 'にん': 'people', 'つ': '(counting things)', '時': "o'clock", '分': 'minute(s)', '時半': 'half past', '月': '(month)', '日': '(day of the month)', '年': '(year)', 'じ': "o'clock", 'ふん': 'minute(s)', 'ぷん': 'minute(s)', 'まい': '(flat things: tickets, paper)', 'ひき': '(animals)', 'ほん': '(long things)'}

# 分かち書きの頭にある、知っている名詞（かな）は切らない（「にほんに」が「に／ほんに」になるのをふせぐ）
_V = json.load(open(DATA, encoding='utf-8'))['V']
KNOWN_NOUNS = [v for v in _V if len(v) >= 2 and not re.search(r'[\u4e00-\u9fff]', v) and not v.endswith(('ます', 'い', 'な'))]

import fugashi
TAG = fugashi.Tagger()

def hira(s):
    return ''.join(chr(ord(c) - 0x60) if 'ァ' <= c <= 'ヶ' else c for c in s)

KANJI = re.compile(r'[一-鿿々]')
MASU = {'ます', 'ませ', 'ましょう', 'まし'}
PUNCT = set('。、「」『』：？！…・（）()　 ,.!?:')


def toks(text, protect=None):
    """protect: {語: 'name' | 'word' | 'known'}。名前や語注つきの語は、形態素解析で切らない。
    いったん「鯱」に置きかえて解析し、あとで元の語にもどす。"""
    if protect:
        alts = []
        for w in sorted(protect, key=len, reverse=True):
            e = re.escape(w)
            alts.append(r'(?:(?<=^)|(?<=[\s「『、。：（！？]))' + e + r'(?=[\s」』、。：）！？]|$|[をはがにでとものへやかよねまより])' if protect[w] == 'known' else e)
        found = []
        text2 = re.sub('|'.join(alts), lambda m: found.append(m.group(0)) or '鯱', text)
        T = toks(text2)
        if sum(t['s'] == '鯱' for t in T) == len(found) and all(t['s'] == '鯱' or '鯱' not in t['s'] for t in T):
            k = 0
            for t in T:
                if t['s'] == '鯱':
                    w = found[k]; k += 1
                    kind = protect[w]
                    t.update(s=w, p1='名詞', p2='固有名詞' if kind == 'name' else '普通名詞', p3='*', ct='', cf='',
                             kana=hira(w), kb=hira(w), ob=w, lemma=w, goshu='固' if kind == 'name' else '和')
            return T
    out = []
    for w in TAG(text):
        f = w.feature
        out.append(dict(s=w.surface, ws=w.white_space, p1=f.pos1, p2=f.pos2, p3=f.pos3, ct=f.cType or '', cf=f.cForm or '',
                        kana=hira(f.kana or w.surface), kb=hira(f.kanaBase or f.kana or w.surface),
                        ob=f.orthBase or w.surface, lemma=f.lemma or w.surface, goshu=f.goshu or ''))
    return out


def reading_of(t, fix):
    if t['s'] in fix:
        return fix[t['s']]
    if KANJI.search(t['s']):
        return t['kana']
    return hira(t['s'])  # かな・数字はそのまま


def ruby(surface, reading):
    """'日よう日','にちようび' -> [['日','にち'],['よう'],['日','び']]"""
    if not KANJI.search(surface):
        return [[surface]]
    parts = re.findall(r'[一-鿿々]+|[^一-鿿々]+', surface)
    pat = ''.join('(.+?)' if KANJI.match(p) else '(' + re.escape(hira(p)) + ')' for p in parts)
    m = re.fullmatch(pat, reading)
    if not m:
        return [[surface, reading]]
    return [[p, g] if KANJI.match(p) else [p] for p, g in zip(parts, m.groups())]


class Book:
    def __init__(self, data):
        self.D = data['D']
        self.byword = {}
        for i, d in enumerate(self.D):
            self.byword.setdefault(d[0].strip(), i)
        self.known = {hira(k) for k in RULES['known']}
        self.kanji = set(RULES['kanji'])

    def entry(self, word, read, gloss):
        if word in self.byword:
            return self.byword[word]
        if not gloss:
            return None
        self.D.append([word, read, gloss])
        self.byword[word] = len(self.D) - 1
        return self.byword[word]


def units(text, fix):
    """形態素をまとまり（タップする語・しない部分）に分ける。"""
    prot = {w: 'word' for w in fix.get('__gloss__', {}) if len(w) > 1}
    prot.update({w: 'known' for w in KNOWN_NOUNS})
    prot.update({w: 'name' for w in fix.get('__names__', ())})
    T = toks(text, prot)
    U, i = [], 0
    known = {hira(k) for k in RULES['known']} | set(fix.get('__extra__', []))
    while i < len(T):
        t = T[i]
        if t['p2'] == '固有名詞' and t['s'] in fix.get('__names__', ()):
            U.append(dict(kind='x', s=t['s'], ws=t['ws'], toks=[t], name=True))
            i += 1
            continue
        # 複合語・すんでいます など：続けて書いた語を、知っている語として最長一致でまとめる
        best = None
        for j in range(min(len(T), i + 6), i, -1):
            seg = T[i:j]
            if any(x['ws'] for x in seg[1:]):
                continue
            r = ''.join(reading_of(x, fix) for x in seg)
            if j == i + 1 and (t['p1'] in ('助詞', '助動詞', '補助記号', '接尾辞') or t['p2'] == '数詞' or KANJI.search(t['s'])):
                continue
            if r in known or ''.join(x['s'] for x in seg) in fix.get('__gloss__', {}):
                best = j
                break
        if best:
            seg = T[i:best]
            sur = ''.join(x['s'] for x in seg)
            U.append(dict(kind='w', s=sur, ws=t['ws'], r=''.join(reading_of(x, fix) for x in seg), word=sur,
                          key=''.join(reading_of(x, fix) for x in seg), toks=seg))
            i = best
            continue
        if t['s'] in fix.get('__names__', ()) or (t['p1'] == '名詞' and t['p2'] == '固有名詞'):
            U.append(dict(kind='x', s=t['s'], ws=t['ws'], toks=[t], name=True))
            i += 1
            continue
        if t['lemma'] == '無い' and U and U[-1]['kind'] == 'x' and U[-1]['s'].endswith(('じゃ', 'では')):
            U.append(dict(kind='x', s=t['s'], ws=t['ws'], toks=[t]))
            i += 1
            continue
        if t['p1'] == '動詞' and not (t['p2'] == '非自立可能' and U and U[-1].get('te')):
            j = i + 1
            while j < len(T) and T[j]['s'] in MASU | {'ん', 'か', 'う'} and not T[j]['ws'] and (T[j]['s'] in MASU or T[j-1]['s'] in MASU or T[j-1]['s'] == 'ん'):
                if T[j]['s'] == 'か':
                    break
                j += 1
            seg = T[i:j]
            r = reading_of(t, fix)
            masu = j > i + 1
            U.append(dict(kind='w', s=''.join(x['s'] for x in seg), ws=t['ws'], r=r, toks=seg, verb=1, masu=masu,
                          word=t['s'] + 'ます', key=r + 'ます', cf=t['cf'],
                          past=any(x['s'] == 'まし' for x in seg)))
            # 終わりの「た」「でした」など
            i = j
            continue
        if t['p1'] == '形容詞' or (t['p1'] == '接尾辞' and t['p2'] == '形容詞的'):
            j = i + 1
            if j < len(T) and T[j]['lemma'] == '無い' and not T[j]['ws']:
                j += 1
            seg = T[i:j]
            r = hira(t['kb'])
            U.append(dict(kind='w', s=''.join(x['s'] for x in seg), ws=t['ws'], r=reading_of(t, fix), toks=seg, adj=1,
                          word=t['ob'] if KANJI.search(t['s']) else hira(t['kb']), key=r, cf=t['cf']))
            i = j
            continue
        if t['p1'] in ('名詞', '副詞', '感動詞', '連体詞', '代名詞', '接続詞', '形状詞', '接頭辞') and t['p2'] not in ('数詞', '固有名詞'):
            r = reading_of(t, fix)
            U.append(dict(kind='w', s=t['s'], ws=t['ws'], r=r, toks=[t], word=t['s'], key=r))
            i += 1
            continue
        # 数字＋助数詞（11時、3人 など）
        if t['p2'] == '数詞':
            j = i + 1
            while j < len(T) and T[j]['p2'] == '数詞' and not T[j]['ws']:
                j += 1
            k2, rest = j, ''
            for c in sorted(COUNTER, key=len, reverse=True):
                rest, k2 = '', j
                while k2 < len(T) and len(rest) < len(c) and not T[k2]['ws']:
                    rest += T[k2]['s']; k2 += 1
                if rest == c:
                    break
            else:
                k2 = None
            if k2 is None and j < len(T) and not T[j]['ws'] and (T[j]['p1'] == '接尾辞' or T[j]['p3'] == '助数詞可能'):
                k2 = j + 1
            if k2:
                seg = T[i:k2]
                sur = ''.join(x['s'] for x in seg)
                U.append(dict(kind='w', s=sur, ws=t['ws'], r=''.join(reading_of(x, fix) for x in seg), toks=seg,
                              word=sur, key='#num', num=1))
                i = k2
                continue
            U.append(dict(kind='x', s=''.join(x['s'] for x in T[i:j]), ws=t['ws'], toks=T[i:j]))
            i = j
            continue
        U.append(dict(kind='x', s=t['s'], ws=t['ws'], toks=[t], name=t['p2'] == '固有名詞'))
        i += 1
    # 「で」+「い」: すんでいます 以外の て形を見つけるための印
    return U, T


def check_grammar(T, U, err, where):
    allow = RULES.get('allow_phrases', [])
    flat = ''.join(t['s'] for t in T)
    for k, t in enumerate(T):
        nxt = T[k + 1] if k + 1 < len(T) else None
        if t['s'] in ('た', 'だ') and t['p1'] == '助動詞' and t['ct'] == '助動詞-タ':
            err.append(f'{where}: 過去形「{t["s"]}」は使えません（まるごと12課まで）')
        if t['p1'] == '助詞' and t['p2'] == '接続助詞' and t['s'] in ('て', 'で'):
            ctx = ''.join(x['s'] for x in T[max(0, k - 1):k + 3])
            if not any(a in ctx for a in allow):
                err.append(f'{where}: て形「{ctx}」は使えません（「すんでいます」だけ可）')
        if t['p1'] == '助詞' and t['p2'] == '接続助詞' and t['s'] in ('から', 'ので', 'けど', 'けれど', 'ば', 'たら', 'のに', 'し'):
            err.append(f'{where}: 接続助詞「{t["s"]}」は使えません')
        if t['p1'] == '助動詞' and t['lemma'] in ('たい', 'れる', 'られる', 'せる', 'させる'):
            err.append(f'{where}: 「{t["s"]}」は使えません')
    for k, u in enumerate(U):
        if u.get('verb') and not u.get('masu'):
            nx = U[k + 1]['s'] if k + 1 < len(U) else ''
            ctx = u['s'] + nx
            if nx.startswith('に') and any(x in ''.join(y['s'] for y in U[k + 1:k + 3]) for x in ('いき', '行き', 'き')):
                continue  # 見に いきます
            if any(a in ''.join(y['s'] for y in U[max(0, k - 1):k + 3]) for a in allow):
                continue
            err.append(f'{where}: 動詞は「〜ます」の形で（「{ctx}」）')
        if u.get('adj') and u.get('cf', '').startswith('連体形'):
            nx = U[k + 1] if k + 1 < len(U) else None
            if nx and nx['kind'] == 'w' and not nx.get('verb') and not nx.get('adj') and not u['ws'] and nx['ws'] == '' and False:
                pass
            if nx and nx['kind'] == 'w' and not nx.get('verb') and not nx.get('adj') and nx['toks'][0]['p1'] == '名詞':
                err.append(f'{where}: 形容詞＋名詞「{u["s"]} {nx["s"]}」は使わない（「〜は 古いです」の形に）')


def addws(out, txt):
    last = out[-1][0]
    if len(last[-1]) > 1:
        last.append([txt])
    else:
        last[-1][0] += txt


def tokens(text, book, fix, gloss, stat, err, where):
    U, T = units(text, {**fix, '__gloss__': gloss, '__extra__': [hira(g) for g in gloss], '__names__': stat['names']})
    check_grammar(T, U, err, where)
    out = []
    for u in U:
        tail = ''
        surf = u['s']
        for ch in surf:
            if KANJI.match(ch) and ch not in book.kanji:
                err.append(f'{where}: 漢字「{ch}」はまだ習っていません（ひらがなで）')
        if u['kind'] == 'x':
            if u['toks'][0]['p1'] in ('名詞',) and u.get('name') is False:
                pass
            seg = [[u['ws'] + surf]] if out and False else [[surf]]
            if u['ws'] and out:
                addws(out, u['ws'])
            elif u['ws']:
                seg = [[u['ws'] + surf]]
            if out and out[-1][1] == -1:
                addws(out, surf)
            else:
                out.append([seg, -1])
            stat['n'] += len(u['toks'])
            continue
        if u['ws'] and out:
            addws(out, u['ws'])
        stat['n'] += 1
        # 語注をさがす
        word, key = u['word'], u['key']
        g = gloss.get(word) or gloss.get(surf) or gloss.get(hira(key))
        if not g and key == '#num':
            num = re.match(r'[0-9０-９一二三四五六七八九十百]+', surf)
            cn = surf[num.end():] if num else ''
            g = f"{num.group(0) if num else ''} {COUNTER.get(cn, cn)}".strip()
            if cn in ('時', 'じ'):
                g = f"{num.group(0)}:00 (o'clock)"
        if not g and word not in book.byword:
            g = GLOSS.get(word) or GLOSS.get(surf)
        idx = None
        if not g:
            for cand in (word, surf, hira(key)):
                if cand in book.byword:
                    idx = book.byword[cand]
                    break
        if idx is None:
            read = hira(key) if key != '#num' else u['r']
            idx = book.entry(word, read, g)
            if idx is None:
                err.append(f'{where}: 「{word}」の英語の語注がありません。原稿の gloss: に書いてください')
                idx = 0
        new = 0
        if key != '#num' and hira(key) not in book.known:
            new = 1
            if word not in stat['new'] or word != stat.get('topic'):
                stat['nn'] += 1
            stat['new'].add(word)
        # ふりがな：活用部分（ます等）は分けて付ける
        head = u['toks'][0]
        if u.get('verb') or u.get('adj'):
            segs = ruby(head['s'], reading_of(head, fix)) + [[''.join(x['s'] for x in u['toks'][1:])]]
            segs = [s for s in segs if s[0]]
        elif u.get('num'):
            nt = [x for x in u['toks'] if x['p2'] == '数詞']
            ct = u['toks'][len(nt):]
            csur = ''.join(x['s'] for x in ct)
            segs = [[''.join(x['s'] for x in nt)]] + ruby(csur, ''.join(reading_of(x, fix) for x in ct))
        else:
            d = book.D[idx]
            segs = ruby(surf, d[1] if d[0].strip() == surf and surf not in fix else u['r'])
        tok = [segs, idx] + ([1] if new else [])
        out.append(tok)
    return out


def jread(text):
    """jReadability（李在鎬 2016）の近似値。"""
    sents = [s for s in re.split(r'[。！？]', text) if s.strip()]
    T = [t for t in toks(text) if t['p1'] not in ('補助記号', '空白')]
    if not T or not sents:
        return 0
    n = len(T)
    kango = sum(t['goshu'] == '漢' for t in T) / n * 100
    wago = sum(t['goshu'] == '和' for t in T) / n * 100
    verb = sum(t['p1'] == '動詞' for t in T) / n * 100
    part = sum(t['p1'] == '助詞' for t in T) / n * 100
    msl = n / len(sents)
    return round(msl * -0.056 + kango * -0.126 + wago * -0.042 + verb * -0.145 + part * -0.044 + 11.724, 2)


def parse(path):
    raw = open(path, encoding='utf-8').read().replace('\r', '')
    head, body, quiz = (raw.split('\n---\n') + ['', ''])[:3]
    meta = {'gloss': {}, 'reading': {}, 'src': []}
    for line in head.split('\n'):
        if ':' not in line or line.startswith('#'):
            continue
        k, v = line.split(':', 1)
        k, v = k.strip(), v.strip()
        if k == 'gloss':
            w, g = v.split('=', 1)
            meta['gloss'][w.strip()] = g.strip()
        elif k == 'reading':
            w, g = v.split('=', 1)
            meta['reading'][w.strip()] = g.strip()
        elif k == 'src':
            t, u = v.rsplit('|', 1)
            meta['src'].append([t.strip(), u.strip()])
        else:
            meta[k] = v
    paras = [p.strip() for p in body.strip().split('\n\n') if p.strip()]
    qs, cur = [], None
    for line in quiz.strip().split('\n'):
        line = line.strip()
        if line.startswith('Q:'):
            cur = [line[2:].strip(), []]
            qs.append(cur)
        elif line.startswith('-') and cur:
            cur[1].append(line[1:].strip())
    return meta, paras, qs


def build(paths, book, errors):
    out = []
    for path in paths:
        meta, paras, qs = parse(path)
        where0 = os.path.relpath(path, ROOT)
        err = []
        for k in ('id', 'title', 'genre', 'theme', 'icon'):
            if not meta.get(k):
                err.append(f'{where0}: 「{k}:」がありません')
        if meta.get('genre') not in RULES['genres']:
            err.append(f'{where0}: genre は {"・".join(RULES["genres"])} のどれか')
        if meta.get('genre') in ('本当の話', 'ニュース') and not meta['src']:
            err.append(f'{where0}: 本当の話・ニュースは src: に根拠のURLを書くこと')
        stat = {'n': 0, 'nn': 0, 'new': set(), 'names': set(meta.get('names', '').split()), 'topic': meta.get('topic', '')}
        fix, gl = meta['reading'], meta['gloss']
        p = [tokens(x, book, fix, gl, stat, err, f'{where0} 本文{i+1}') for i, x in enumerate(paras)]
        body_stat = {'n': stat['n'], 'nn': stat['nn'], 'new': set(stat['new'])}
        q = []
        for i, (qq, opts) in enumerate(qs):
            if len(opts) != 3:
                err.append(f'{where0}: 問題{i+1}の選択肢は3つ（最初が正解）')
            q.append([tokens(qq, book, fix, gl, stat, err, f'{where0} 問題{i+1}'),
                      [tokens(o, book, fix, gl, stat, err, f'{where0} 問題{i+1}の選択肢') for o in opts]])
        if len(qs) != 2:
            err.append(f'{where0}: チェック問題は2つ')
        text = ''.join(paras)
        c = len([ch for ch in text if ch not in PUNCT and not ch.isspace()])
        lo, hi = RULES['length']
        if not lo <= c <= hi:
            err.append(f'{where0}: 長さ {c}字（{lo}〜{hi}字に）')
        ratio = body_stat['nn'] / max(1, body_stat['n'])
        if len(body_stat['new']) > RULES['max_new_words'] or ratio > RULES['max_new_ratio']:
            err.append(f'{where0}: リストにない語が多すぎます {sorted(body_stat["new"])}（{ratio:.1%}）。'
                       f'{RULES["max_new_words"]}語・{RULES["max_new_ratio"]:.0%}まで')
        s = {'l': 'A1', 'g': 'k', 'n': meta['id'], 's': meta['genre'], 't': meta['title'], 'p': p, 'q': q,
             'c': str(c), 'rb': str(jread(text)), 'th': meta['theme'], 'ic': meta.get('icon', '📖')}
        if meta['src']:
            s['src'] = meta['src']
        print(f'{where0}: {c}字  新しい語 {sorted(body_stat["new"]) or "なし"}（{ratio:.1%}）  jR {s["rb"]}  ' + ('OK' if not err else f'エラー {len(err)}'))
        errors += err
        out.append(s)
    return out


def main():
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    check = '--check' in sys.argv
    data = json.load(open(DATA, encoding='utf-8'))
    book = Book(data)
    paths = []
    for a in args:
        paths += sorted(glob.glob(os.path.join(a, '*.txt'))) if os.path.isdir(a) else [a]
    errors = []
    new = build(paths, book, errors)
    ids = [s['n'] for s in new]
    if len(set(ids)) != len(ids):
        errors.append('id が重なっています')
    old_ids = {s['n'] for s in data['S'] if 'w' in s}
    if errors:
        print('\n'.join(['', 'エラー:'] + errors))
        sys.exit(1)
    if check:
        print('検査だけ。data.json は変えていません。')
        return
    batch = os.path.basename(os.path.normpath(args[0])) if args else ''
    today = datetime.date.today().isoformat()
    keep = [s for s in data['S'] if s['n'] not in ids]
    for s in new:
        prev = next((x for x in data['S'] if x['n'] == s['n']), None)
        s['w'] = prev['w'] if prev else batch
        s['st'] = prev['st'] if prev else 'new'
        s['since'] = prev['since'] if prev else today
    data['S'] = keep + new
    data['D'] = book.D
    json.dump(data, open(DATA, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    print(f'data.json に {len(new)}話を入れました。')


if __name__ == '__main__':
    main()
