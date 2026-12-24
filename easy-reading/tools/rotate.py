#!/usr/bin/env python3
"""毎週の入れかえ。本棚はいつも25話。新作も前からある話も一緒に「見た人のうち気に入った人の割合」で並べ、
十分に見られた話の下から最大5話を退場させる。空いた数だけ新作を足す。

  python3 tools/rotate.py            # 条件を満たせば入れかえる
  python3 tools/rotate.py --dry-run  # 結果を表示するだけ
  python3 tools/rotate.py --force    # 票が少なくても入れかえる
  python3 tools/rotate.py --catalog  # これまでの話（退場したものも）の一覧。新作のテーマ選びに使う（星は出さない）
  python3 tools/rotate.py --catalog --scores  # 同じ一覧に星と状態もつける（人が見る用。新作づくりには使わない）

最後の行に JSON を出す: {"rotated": bool, "need_new": bool, "need_count": 数, "reason": "..."}
need_new が true のときだけ、need_count の数だけ新作を作る。
"""
import json, re, os, sys, csv, datetime, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DATA = os.path.join(ROOT, 'data.json')
ARCH = os.path.join(HERE, 'archive')
RETIRED = os.path.join(ARCH, 'retired.json')
LOG = os.path.join(ARCH, 'rotation-log.csv')

MIN_DAYS = 6       # 新作を出してから最低6日
MIN_VOTES = 10     # 今週の新作の星の合計が10票未満なら、もう1週間ようすを見る
SHELF = 25         # 本棚の数。新作も前からある話も一緒に比べ、毎週いつもこの数に戻す
SWAP = 5           # 1回に入れかえる数
MIN_SEEN = 5       # 見た人がこれより少ない話は、まだ落とさない
PRIOR_MEAN, PRIOR_N = 3, 2   # ページの並べかえと同じ式
LIKE_PRIOR = (1, 3)          # 見た人が少ない話は、割合を 1/3 に寄せる


def sid(s):
    return f"{s['l']}-{s['g']}-{s['n']}".lower()


def config():
    t = open(os.path.join(ROOT, 'config.js'), encoding='utf-8').read()
    g = re.search(r"gas:\s*'([^']*)'", t)
    u = re.search(r"url:\s*'([^']*)'", t)
    k = re.search(r"key:\s*'([^']*)'", t)
    return (g.group(1) if g else ''), (u.group(1) if u else ''), (k.group(1) if k else '')


def stats():
    gas, url, key = config()
    if gas:  # Google スプレッドシート＋GAS（GET は読むだけ）
        with urllib.request.urlopen(gas + ('&' if '?' in gas else '?') + 'f=stats', timeout=60) as r:
            return {x['story']: x for x in json.load(r)}
    if not url or not key:
        return None
    req = urllib.request.Request(url.rstrip('/') + '/rest/v1/rpc/minato_stats', data=b'{}', method='POST',
                                 headers={'apikey': key, 'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=30) as r:
        return {x['story']: x for x in json.load(r)}


def score(x):
    # フィード版の数（likes / seen）があれば「気に入った人の割合」で並べる。
    # likes は、ハートを付けた人と星4以上を付けた人を合わせた数（GAS の stats を見る）
    if 'seen' in x:
        return (int(x.get('likes') or 0) + LIKE_PRIOR[0]) / (int(x.get('seen') or 0) + LIKE_PRIOR[1])
    n = int(x.get('n') or 0)
    return (((float(x.get('avg') or 0)) * n + PRIOR_MEAN * PRIOR_N) / (n + PRIOR_N) - 1) / 4


def votes_of(x):
    return int(x.get('seen') if 'seen' in x else x.get('n') or 0)


def text_of(s):
    return ''.join(seg[0] for p in s['p'] for t in p for seg in t[0])


def catalog(data, scores=False):
    """新作づくりのための一覧。ふだんは星も「残った／退場した」も出さない（新作が人気に寄らないように）。
    scores=True（--catalog --scores）のときだけ、人が見るために星と状態を出す。"""
    retired = json.load(open(RETIRED, encoding='utf-8')) if os.path.exists(RETIRED) else []
    rows = [(s, 'library' if s.get('st') != 'new' else 'this week') for s in data['S'] if s['g'] == 'k'] + [(s, 'retired') for s in retired]
    from collections import Counter, defaultdict
    g = Counter(s['s'] for s, _ in rows)
    if not scores:
        rows.sort(key=lambda r: (r[0].get('w', ''), str(r[0]['n']).zfill(3)))
        print('id | ジャンル | 題 | テーマ | 冒頭')
        for s, _ in rows:
            print(f"{s['n']} | {s['s']} | {s['t']} | {s.get('th', '')} | {text_of(s)[:60]}")
        print('\nジャンル別: ' + '、'.join(f"{k} {v}話" for k, v in g.most_common()))
        return
    try:
        st = stats() or {}
    except Exception:
        st = {}
    print('id | 状態 | ジャンル | 題 | テーマ | 星(票) | 冒頭')
    for s, state in rows:
        x = st.get(sid(s)) or s.get('fin') or {}
        print(f"{s['n']} | {state} | {s['s']} | {s['t']} | {s.get('th', '')} | {x.get('avg', '-')}({x.get('n', 0)}) | {text_of(s)[:60]}")
    sc = defaultdict(list)
    for s, _ in rows:
        x = st.get(sid(s)) or s.get('fin') or {}
        if x.get('n'):
            sc[s['s']].append(float(x['avg']))
    print('\nジャンル別: ' + '、'.join(f"{k} {v}話" + (f"（平均★{sum(sc[k])/len(sc[k]):.1f}）" if sc[k] else '') for k, v in g.most_common()))


def main():
    dry, force = '--dry-run' in sys.argv, '--force' in sys.argv
    data = json.load(open(DATA, encoding='utf-8'))
    if '--catalog' in sys.argv:
        return catalog(data, '--scores' in sys.argv)
    batch = [s for s in data['S'] if s.get('st') == 'new']
    today = datetime.date.today()
    if not batch:
        print(json.dumps({'rotated': False, 'need_new': True, 'need_count': SWAP, 'reason': '今週の新作がないので作る'}, ensure_ascii=False))
        return
    try:
        st = stats()
    except Exception as e:
        print(json.dumps({'rotated': False, 'need_new': False, 'reason': f'評価のデータ（GAS）に届かない: {e}'}, ensure_ascii=False))
        return
    if st is None and not force:
        print(json.dumps({'rotated': False, 'need_new': False, 'reason': 'config.js に GAS（または Supabase）がまだ入っていない（評価が集まらないので入れかえない）'}, ensure_ascii=False))
        return
    st = st or {}
    since = min(datetime.date.fromisoformat(s['since']) for s in batch)
    votes = sum(votes_of(st.get(sid(s)) or {}) for s in batch)
    days = (today - since).days
    print(f'今週の新作 {len(batch)}話（{since} から {days}日）、評価 {votes}人（星を付けた人＋フィードで見た人）')
    if not force and days < MIN_DAYS:
        print(json.dumps({'rotated': False, 'need_new': False, 'reason': f'まだ{days}日目'}, ensure_ascii=False))
        return
    if not force and votes < MIN_VOTES:
        print(json.dumps({'rotated': False, 'need_new': False, 'reason': f'評価が{votes}人で、{MIN_VOTES}人に足りない。もう1週間このまま'}, ensure_ascii=False))
        return
    shelf = [s for s in data['S'] if s['g'] == 'k']
    get = lambda s: st.get(sid(s)) or {}
    order = sorted(shelf, key=lambda s: (score(get(s)), votes_of(get(s)), int(get(s).get('reads') or 0)), reverse=True)
    # 十分に見られた話どうしで比べ、下から落とす。比べられる話が少ないうちは、その3分の1までにする
    # （そうしないと、よく読まれた人気の話から先に落ちてしまう）
    judged = [s for s in order if votes_of(get(s)) >= MIN_SEEN]
    n_drop = min(max(0, len(shelf) - (SHELF - SWAP)), len(judged) // 3)
    drop = judged[len(judged) - n_drop:]
    keep = [s for s in order if s not in drop]
    need = max(0, SHELF - len(keep))
    for i, s in enumerate(order, 1):
        x = st.get(sid(s)) or {}
        print(f"{i:2}. {'残す' if s in keep else '退場'}{'' if s in judged else '（まだ比べない）'}  {s['t']}（{s['s']}）♡{x.get('likes', '-')}/{x.get('seen', '-')}人 ★{x.get('avg', '-')} {x.get('n', 0)}票 コメント{x.get('c', 0)} 読了{x.get('reads', 0)}")
    if dry:
        print(json.dumps({'rotated': False, 'need_new': False, 'need_count': need, 'reason': 'dry-run'}, ensure_ascii=False))
        return
    os.makedirs(ARCH, exist_ok=True)
    new_log = not os.path.exists(LOG)
    with open(LOG, 'a', newline='', encoding='utf-8') as f:
        w = csv.writer(f)
        if new_log:
            w.writerow(['date', 'batch', 'story', 'title', 'genre', 'theme', 'rank', 'avg', 'n', 'comments', 'reads', 'result', 'likes', 'seen', 'hearts'])
        for i, s in enumerate(order, 1):
            x = st.get(sid(s)) or {}
            w.writerow([today.isoformat(), s.get('w', ''), sid(s), s['t'], s['s'], s.get('th', ''), i, x.get('avg', ''),
                        x.get('n', 0), x.get('c', 0), x.get('reads', 0), 'keep' if s in keep else 'retire',
                        x.get('likes', ''), x.get('seen', ''), x.get('hearts', '')])
    for s in batch + [d for d in drop if d not in batch]:
        x = st.get(sid(s)) or {}
        s['fin'] = {'avg': x.get('avg'), 'n': x.get('n', 0), 'c': x.get('c', 0), 'reads': x.get('reads', 0),
                    'likes': x.get('likes'), 'seen': x.get('seen'), 'hearts': x.get('hearts'), 'date': today.isoformat()}
    for s in batch:
        s['st'] = 'lib'
    retired = json.load(open(RETIRED, encoding='utf-8')) if os.path.exists(RETIRED) else []
    retired += drop
    json.dump(retired, open(RETIRED, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    data['S'] = [s for s in data['S'] if s not in drop]
    json.dump(data, open(DATA, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    print(json.dumps({'rotated': True, 'need_new': need > 0, 'need_count': need, 'reason': f'{len(drop)}話が退場、{len(keep)}話が残る。新作は{need}話'}, ensure_ascii=False))


if __name__ == '__main__':
    main()
