#!/usr/bin/env python3
"""読書の長さと、また来たか（帰ってきたか）を集計する。研究に同意した人のデータだけを使う。

使い方:
  スプレッドシートの visit シートと consent シートを CSV でダウンロードして（［ファイル］→［ダウンロード］→ CSV）
  python3 tools/engagement.py visit.csv consent.csv [--ver 2027-01] [--out 出力フォルダ]

出すもの（画面と CSV）:
  - 1回の訪問あたりの読書時間（分）・カード数・話の数
  - 人（ブラウザー）ごとの訪問回数・来た日数・合計時間・いちばん長く続けて来た日数
  - 翌日にまた来た割合、7日以内にまた来た割合、2日以上来た割合
  - 週ごとの来た人数と、1人あたりの来た日数
  - 読むのをやめた場所（どの話・何枚目のカード）
日付は日本時間で数える。
"""
import csv, sys, os, datetime, statistics as st
from collections import defaultdict, Counter

JST = datetime.timezone(datetime.timedelta(hours=9))


def when(s):
    s = (s or '').strip()
    if not s:
        return None
    for f in ('%Y-%m-%dT%H:%M:%S.%fZ', '%Y-%m-%dT%H:%M:%SZ', '%Y/%m/%d %H:%M:%S', '%Y-%m-%d %H:%M:%S', '%Y/%m/%d %H:%M'):
        try:
            d = datetime.datetime.strptime(s, f)
            # 末尾 Z は UTC。スプレッドシートの書式（スラッシュ）は日本時間として読む
            return d.replace(tzinfo=datetime.timezone.utc if s.endswith('Z') else JST).astimezone(JST)
        except ValueError:
            pass
    raise ValueError(f'日時が読めません: {s}')


def yes(x):
    return str(x).strip().upper() == 'TRUE'


def rows(path):
    with open(path, encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))


def pct(a, b):
    return f'{a}/{b}（{a / b:.0%}）' if b else '0/0'


def summary(xs):
    xs = list(xs)
    if not xs:
        return '-'
    q = st.quantiles(xs, n=4) if len(xs) >= 2 else [xs[0]] * 3
    return f'平均 {st.mean(xs):.1f}・中央値 {st.median(xs):.1f}（四分位 {q[0]:.1f}〜{q[2]:.1f}）'


def main():
    opt = lambda k: sys.argv[sys.argv.index(k) + 1] if k in sys.argv[:-1] else None
    ver, out = opt('--ver'), opt('--out')
    skip = {i + 1 for i, a in enumerate(sys.argv) if a in ('--ver', '--out')}
    args = [a for i, a in enumerate(sys.argv) if i and i not in skip and not a.startswith('--')]
    if len(args) < 2:
        sys.exit(__doc__)
    visit_csv, consent_csv = args[0], args[1]

    # 同意：ブラウザーごとに、いちばん新しい答えだけを見る（取り消した人は全部はずす）
    latest = {}
    for r in sorted(rows(consent_csv), key=lambda r: when(r['at'])):
        if ver and r['ver'] != ver:
            continue
        latest[r['dev']] = yes(r['ok'])
    ok = {d for d, v in latest.items() if v}

    V = [r for r in rows(visit_csv) if r['dev'] in ok and (not ver or r['ver'] == ver)]
    for r in V:
        r['_start'], r['_last'] = when(r['start']), when(r['last'])
        r['_min'] = int(float(r['active_secs'] or 0)) / 60
        r['_cards'], r['_stories'] = int(float(r['cards'] or 0)), int(float(r['stories'] or 0))
    V = [r for r in V if r['_start'] and r['_cards'] > 0]  # 1枚も見ていない訪問は数えない

    print(f'同意している人（ブラウザー）: {len(ok)}　記録のある人: {len({r["dev"] for r in V})}　訪問: {len(V)}')
    if not V:
        return
    print('\n■ 1回の訪問あたり')
    print('  読書時間（分）:', summary(r['_min'] for r in V))
    print('  カード:', summary(r['_cards'] for r in V))
    print('  話:', summary(r['_stories'] for r in V))

    by = defaultdict(list)
    for r in V:
        by[r['dev']].append(r)
    per = []
    for dev, rs in by.items():
        days = sorted({r['_start'].date() for r in rs})
        run = best = 1
        for a, b in zip(days, days[1:]):
            run = run + 1 if (b - a).days == 1 else 1
            best = max(best, run)
        first = days[0]
        per.append({'dev': dev, 'visits': len(rs), 'days': len(days), 'minutes': round(sum(r['_min'] for r in rs), 1),
                    'cards': sum(r['_cards'] for r in rs), 'first': first.isoformat(), 'last': days[-1].isoformat(),
                    'best_streak': best if len(days) > 1 else 1,
                    'next_day': int(first + datetime.timedelta(days=1) in days),
                    'within_7': int(any(0 < (d - first).days <= 7 for d in days))})
    today = max(r['_last'] or r['_start'] for r in V).date()
    print('\n■ 人ごと')
    print('  訪問回数:', summary(p['visits'] for p in per))
    print('  来た日数:', summary(p['days'] for p in per))
    print('  合計の読書時間（分）:', summary(p['minutes'] for p in per))
    print('  いちばん長く続けて来た日数:', summary(p['best_streak'] for p in per))
    # 翌日・7日以内は、その日数がすでに過ぎた人だけで割る
    p1 = [p for p in per if (today - datetime.date.fromisoformat(p['first'])).days >= 1]
    p7 = [p for p in per if (today - datetime.date.fromisoformat(p['first'])).days >= 7]
    print('\n■ また来たか（はじめて来た日から数える）')
    print('  翌日にまた来た:', pct(sum(p['next_day'] for p in p1), len(p1)))
    print('  7日以内にまた来た:', pct(sum(p['within_7'] for p in p7), len(p7)))
    print('  2日以上来た:', pct(sum(p['days'] >= 2 for p in per), len(per)))

    print('\n■ 週ごと（月曜はじまり）')
    wk = defaultdict(lambda: defaultdict(set))
    for r in V:
        d = r['_start'].date()
        wk[d - datetime.timedelta(days=d.weekday())][r['dev']].add(d)
    weekly = []
    for w in sorted(wk):
        ds = [len(x) for x in wk[w].values()]
        weekly.append({'week': w.isoformat(), 'people': len(ds), 'days_per_person': round(st.mean(ds), 2),
                       'minutes': round(sum(r['_min'] for r in V if r['_start'].date() - datetime.timedelta(days=r['_start'].weekday()) == w), 1)})
        print(f"  {w}の週: {len(ds)}人、1人あたり {st.mean(ds):.2f}日、合計 {weekly[-1]['minutes']}分")

    print('\n■ 読むのをやめた場所（訪問の最後に見ていた話・カード）')
    ex = Counter(r['exit_story'] for r in V if r['exit_story'])
    for k, n in ex.most_common(10):
        cards = Counter(int(float(r['exit_card'] or 0)) + 1 for r in V if r['exit_story'] == k)
        print(f'  {k}: {n}回（何枚目で: ' + '、'.join(f'{c}枚目 {m}' for c, m in sorted(cards.items())) + '）')

    if out:
        os.makedirs(out, exist_ok=True)
        for name, data in (('per_person.csv', per), ('weekly.csv', weekly),
                           ('sessions.csv', [{'session': r['session'], 'dev': r['dev'], 'start': r['_start'].isoformat(), 'minutes': round(r['_min'], 2),
                                               'cards': r['_cards'], 'stories': r['_stories'], 'exit_story': r['exit_story'], 'exit_card': r['exit_card']} for r in V])):
            with open(os.path.join(out, name), 'w', encoding='utf-8-sig', newline='') as f:
                w = csv.DictWriter(f, fieldnames=list(data[0].keys()))
                w.writeheader(); w.writerows(data)
        print(f'\nCSV を {out} に書きました。')


if __name__ == '__main__':
    main()
