"""国際交流基金の公式Excelから、1〜12課の語彙リスト goi_1-12.csv を作る（リスト自体は再配布しない）。
https://marugoto.jpf.go.jp/teacher/resource/starter_c/ の語彙インデックスと表現インデックスを同じフォルダに置いて実行する。"""
import openpyxl,re,csv
L=lambda f,i:openpyxl.load_workbook(f,data_only=True).worksheets[i]
rows=[]
for r in L('starter_competences_vocabulary_index.xlsx',1).iter_rows(min_row=4,values_only=True):
    m=re.match(r'(\d+)',str(r[1])) if r[0] else None
    if m and int(m[1])<=12: rows.append([int(m[1]),r[2],r[3],re.sub(r'^\d+ ','',r[6] or '')])
for r in L('starter_competences_phrase_index.xlsx',0).iter_rows(min_row=3,values_only=True):
    m=re.match(r'(\d+)',str(r[6])) if r[0] else None
    if m and int(m[1])<=12: rows.append([int(m[1]),r[1],r[2],'表現'])
rows.sort(key=lambda x:x[0]);w=csv.writer(open('goi_1-12.csv','w',encoding='utf-8-sig',newline=''))
w.writerow(['初出課','かな','表記','品詞']);w.writerows(rows);print(len(rows))
