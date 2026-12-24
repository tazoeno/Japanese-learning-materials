"""まるごと入門りかい1〜12課の公式語彙に対するカバー率を数える。
使い方: python3 coverage.py goi.csv names.txt stories.txt ...   (stories.txt は「### 番号 / 題： / 本文」の形)
数え方（結果を見る前に決めたもの）
 ・本文だけを数える（題は入れない）。延べ語数。
 ・リストの語は最長一致でまとめて1語。動詞は「ます」形、形容詞は「〜い」の形で照合する。
 ・助詞、助動詞（です等）、数字と数字についた助数詞、名前は「リストにない語」に数えない。
 ・cov_all  = 1 - リストにない語 / 全部の語（助詞なども分母に入れる。プロンプトの定義）
 ・cov_cont = 1 - リストにない語 / 内容語（助詞・助動詞・数字・名前を分母から外す。厳しい定義）
"""
import csv,re,sys,json
import fugashi
T=fugashi.Tagger()
hira=lambda s:''.join(chr(ord(c)-96) if 'ァ'<=c<='ヶ' else c for c in s)
def load(p):
    K=set()
    for r in csv.DictReader(open(p,encoding='utf-8-sig')):
        for col in('かな','表記'):
            s=re.sub(r'[ 　？～〜]','',r[col])
            for x in re.split(r'[／/]',s):
                if re.fullmatch(r'[（(].*[)）]',x): x=x[1:-1]
                K.add(hira(re.sub(r'[（(].*?[)）]','',x)))
                for m in re.findall(r'[（(](.*?)[)）]',x):
                    if len(m)>1 and '～' not in m and m not in('～ない','ございます'): K.add(hira(m))
                K.add(hira(re.sub(r'[（()）]','',x)))
    K|={'わかります','すんでいます','ないです'}
    return {k for k in K if k}
def rd(w):
    f=w.feature; return hira(f.kana) if getattr(f,'kana',None) and re.search('[一-龠々]',w.surface) else hira(w.surface)
PT=r'(?:は|が|を|に|で|と|も|の|へ|や|から|まで|だけ|ぐらい|ごろ|さん|です|じゃ|ない|しません|します|しましょう|しませんか|か|ね|よ)*'
def analyse(text,K,names):
    # リストの1語（おとこのひと、おんなのこ 等）が分かち書きで離れている場合はつなぐ
    text=re.sub(r'(おとこ|おんな)の[ 　]+(ひと|こ)',r'\1の\2',text)
    out=[]   # (表層, 種類)  種類: f=機能語 n=数字 m=名前 k=リストの語 u=リストにない語
    for chunk in re.split(r'\s+',text):
        core=re.sub(r'[「」『』。、！？!?…・：:（）()]','',chunk)
        # 文節が「リストの語・名前・数字の時刻」＋助詞類だけなら、形態素解析に頼らず先に決める
        best=None
        for n in range(len(core),0,-1):
            h,t=core[:n],core[n:]
            kind='m' if h in names else 'k' if hira(h) in K or (hira(h)+'します') in K and t.startswith('し') else 'n' if re.fullmatch(r'[0-9０-９一二三四五六七八九十]+(時半?|分|日|月|さい|じかん|にん|年)?',h) else None
            if kind and re.fullmatch(PT,t): best=(h,kind,t);break
        if best:
            out.append(best[:2])
            if best[2] and not best[2].startswith('し'): out+= [(w.surface,'f') for w in T(best[2])]
            continue
        W=[w for w in T(chunk)]; i=0
        while i<len(W):
            w=W[i];p1=w.feature.pos1;p2=w.feature.pos2
            if p1 in('補助記号','記号','空白'): i+=1;continue
            hit=0
            for j in range(min(len(W),i+7),i,-1):
                s=''.join(x.surface for x in W[i:j])
                if s in names: out.append((s,'m'));hit=j;break
                if j==i+1 and p1 in('助詞','助動詞'): continue
                if hira(s) in K or ''.join(rd(x) for x in W[i:j]) in K: out.append((s,'k'));hit=j;break
            if hit: i=hit;continue
            if p2=='数詞' or re.fullmatch(r'[0-9０-９]+',w.surface):
                j=i+1
                while j<len(W) and (W[j].feature.pos2=='数詞' or W[j].feature.pos1=='接尾辞' or '助数詞可能' in (W[j].feature.pos3 or '')): j+=1
                out.append((''.join(x.surface for x in W[i:j]),'n'));i=j;continue
            if p1 in('助詞','助動詞'): out.append((w.surface,'f'));i+=1;continue
            if p1=='動詞':
                j=i+1
                while j<len(W) and W[j].feature.pos1=='助動詞': j+=1
                ok=(rd(w)+'ます') in K
                out.append((''.join(x.surface for x in W[i:j]),'k' if ok else 'u'));i=j;continue
            if p1=='形容詞':
                b=hira(w.feature.kanaBase or '') if getattr(w.feature,'kanaBase',None) else ''
                ob=hira(w.feature.orthBase or '')
                ok=b in K or ob in K or w.feature.lemma in('無い','良い')
                out.append((w.surface,'k' if ok else 'u'));i+=1;continue
            out.append((w.surface,'u'));i+=1
    return out
def stories(p):
    t=open(p,encoding='utf-8').read(); S=[]
    for b in re.split(r'(?m)^###\s*',t)[1:]:
        n,_,rest=b.partition('\n'); m=re.search(r'題[：:]\s*(.*)',rest)
        S.append((n.strip(),m[1].strip() if m else '',rest[m.end():].strip() if m else rest.strip()))
    return S
if __name__=='__main__':
    K=load(sys.argv[1]);names=set(open(sys.argv[2],encoding='utf-8').read().split()); R=[]
    for p in sys.argv[3:]:
        for n,t,b in stories(p):
            A=analyse(b,K,names);u=[s for s,k in A if k=='u'];c=[s for s,k in A if k in'ku']
            R.append(dict(file=p.split('/')[-1] if p.count('/')<2 else '/'.join(p.split('/')[-2:]),no=n,title=t,chars=len(re.sub(r'[\s、。「」！？：:・…]','',b)),words=len(A),content=len(c),off=len(u),cov_all=round(1-len(u)/len(A),4),cov_cont=round(1-len(u)/max(1,len(c)),4),offwords=' '.join(u)))
    json.dump(R,open('coverage.json','w'),ensure_ascii=False,indent=0)
    for r in R: print(r['file'],r['no'],r['title'],r['chars'],r['words'],f"{r['cov_all']:.1%} {r['cov_cont']:.1%}",r['offwords'])
    n=len(R);print('平均',f"{sum(r['cov_all'] for r in R)/n:.1%} {sum(r['cov_cont'] for r in R)/n:.1%}",'98%以上',sum(r['cov_all']>=.98 for r in R),sum(r['cov_cont']>=.98 for r in R),'/',n)
