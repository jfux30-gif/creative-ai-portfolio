from pathlib import Path
from html.parser import HTMLParser
from urllib.parse import urlsplit,unquote
from zipfile import ZipFile
root=Path(__file__).resolve().parent/'dist'
class Check(HTMLParser):
 def handle_starttag(self,tag,attrs):
  for key,v in attrs:
   if key not in ('href','poster','src') or not v: continue
   u=urlsplit(v)
   if u.scheme or not u.path: continue
   target=(self.page.parent/unquote(u.path)).resolve()
   assert target.is_relative_to(root) and target.is_file(), (self.page,v)
p=Check()
for page in root.rglob('*.html'):
 p.page=page
 p.feed(page.read_text())
assert len(list(root.rglob('*.html')))==7
for z in root.glob('downloads/*.zip'):
 with ZipFile(z) as f: assert f.testzip() is None
print('Validated seven pages, local links, media paths and download archives.')
