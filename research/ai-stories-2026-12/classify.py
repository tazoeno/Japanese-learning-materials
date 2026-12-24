import csv,collections,json,random
from coverage import stories
T={1:'正体がわかる',2:'言うこととすることが違う',3:'やさしさ・つながり',4:'ことば遊び',5:'裏目・すれ違い',6:'くり返し・ループ',7:'不気味な終わり',8:'できるようになる',9:'出来事だけ',10:'その他'}
C={1:[1,2,1,5,2,1,5,7,1,6],2:[5,6,4,2,3,2,5,5,1,3],3:[3,3,6,2,1,7,5,1,3,3],4:[1,1,1,3,1,3,2,3,7,6],5:[5,1,1,1,3,3,5,7,4,3]}
P={'A 家の食べ物が消え、犯人をさがす':[(1,6),(2,9),(3,8),(4,5),(5,4)],
'B 部屋にいる幽霊と人の交流':[(1,2),(2,5),(3,1),(5,3)],
'C 未来の自分を名のるメールが届く':[(1,3),(4,3),(5,6)],
'D 相手に好みを合わせてデートし、最後に本音が出る':[(1,5),(3,4),(4,7)],
'E ネットの友だちが、思いがけない形で現れる':[(1,9),(2,6),(3,9)],
'F 部屋の時計や家具が持ち主のことを語る':[(1,4),(4,6),(5,5)],
'G ねこが飼い主を「ペット」と呼ぶ':[(1,1),(4,1)],
'H 一ぴきのねこが、三つの名前で三つの家に通う':[(2,2),(3,2)],
'I 箱や盆栽の中に、自分の世界が入れ子になっている':[(1,8),(5,8)]}
inv={x:k for k,v in P.items() for x in v}
rows=[];S={}
for r in C:
    for n,t,b in stories(f'claude_{r}.txt'):
        S[(r,int(n))]=(t,b);k=C[r][int(n)-1];rows.append([r,n,t,k,T[k],inv.get((r,int(n)),'')])
csv.writer(open('classification.csv','w',encoding='utf-8-sig',newline='')).writerows([['回','話','題','型番号','型','同じ筋の組']]+rows)
c=collections.Counter(x[3] for x in rows);print({T[k]:v for k,v in c.most_common()},sum(c.values()))
print('同じ筋',len(inv),{k:(len(v),len({a for a,_ in v})) for k,v in P.items()})
print('回ごとの重なり',collections.Counter(a for a,_ in inv))
# 判定用：各回2話を乱数で選び、番号を伏せて並べる（乱数の種 20261224）
random.seed(20261224);pick=[(r,n) for r in C for n in random.sample(range(1,11),2)];random.shuffle(pick)
json.dump({i+1:p for i,p in enumerate(pick)},open('key.json','w'))
open('自然さの判定.md','w').write('# 自然さの判定（10話）\n\n話ごとに「日本語が不自然」「話の筋が不自然」に当てはまるかを見てください。\n\n'+'\n\n---\n\n'.join(f'## {i+1}　{S[p][0]}\n\n'+S[p][1].replace('\n','  \n') for i,p in enumerate(pick))+'\n')
print(pick)
