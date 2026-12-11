"""Download public IFPRI CSV; validate format and save without changing source."""
import argparse, csv, io, pathlib, urllib.request
URL = 'https://docs.google.com/spreadsheets/d/e/2PACX-1vTBH0AbRa8aL-E6uHtsiRBwx5-ZuGUExikKSaQoxh7sYYJFtekOGQClUPblyUZpqyW27USuyqzCQNf6/pub?gid=296608313&output=csv&single=true'

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--output', type=pathlib.Path, default=pathlib.Path(__file__).resolve().parents[1]/'data/raw/ifpri_original.csv')
    a=p.parse_args()
    req=urllib.request.Request(URL, headers={'User-Agent':'Mozilla/5.0'})
    with urllib.request.urlopen(req,timeout=60) as response:
        raw=response.read()
        if 'html' in response.headers.get('Content-Type','').lower():
            raise ValueError('Получен HTML вместо CSV. Скачайте вручную по ссылке в README.')
    text=raw.decode('utf-8-sig')
    if text.lstrip().startswith('<'): raise ValueError('Получен HTML вместо CSV')
    reader=csv.reader(io.StringIO(text)); header=next(reader,[]); count=sum(bool(row) for row in reader)
    if len(header)<2 or not count: raise ValueError('CSV пуст или некорректен')
    a.output.parent.mkdir(parents=True,exist_ok=True)
    a.output.write_bytes(raw)
    print(f'Сохранено {count} строк: {a.output}')
    print('Поля источника:',header)
    print('До использования проверьте охват, даты объявления и коды HS; сырая выгрузка может включать тестовый период.')
if __name__=='__main__': main()
