"""Static gallery and project archive builder."""
from pathlib import Path
from html import escape as e
import json
from zipfile import ZipFile, ZIP_DEFLATED, ZipInfo
from template_text import markdown,copy_heading
import shutil
SITE=Path(__file__).resolve().parent
root=SITE.parent
out=root/'dist'
PROJECTS=json.loads((root/'projects.json').read_text())
alts=['A loom weaves photographs, letters, and sheet music into a sunset tapestry.','A purple collage brings microphones, vinyl, a radio, and a sketchbook together.','A viewer faces a printed abstract work as a memory appears in their shadow.','A clay vessel and a translucent geometric vessel share a sunlit table.','A robot shapes a luminous spiral near an open sketchbook.','Light streams from notebook drawings into a glass chamber.','A figure touches a glass sphere above a reflected memory.','A small robot tends a glowing sculpture in a misty teal chamber.','A painted robot chamber with a microphone, record, and sketchbook.','Golden light reflects in water beneath monumental teal towers.']
def link(url,label,button=True):
 attrs=' class="button"' if button else ''
 if url.endswith('ThomasAssistant_Trailer.mp4'): attrs+=' download'
 return f'<a{attrs} href="{e(url,quote=True)}">{e(label)}</a>'
def img(src,alt): return f'<img src="{src}" alt="{e(alt,quote=True)}" loading="lazy">'
def shell(title,prefix,body):
 return f'''<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>{e(title)} · Justin Fu</title><script src="{prefix}copy.js" defer></script><link rel="stylesheet" href="{prefix}styles.css"><body><a class="skip" href="#content">Skip to content</a><header><a href="{prefix}index.html"><b class="mark" aria-hidden="true">jf</b> Justin Fu</a><a href="{prefix}index.html#work">Browse projects</a></header><main id="content">{body}</main><footer>Justin Fu <span>DDA500 · Fall 2026</span></footer></body></html>'''

archive_dir=SITE/'deliverables'
archive_dir.mkdir(exist_ok=True)
def package(name,folders):
 target=archive_dir/f'justin-fu-{name}.zip'
 with ZipFile(target,'w') as z:
  for d in folders:
   for f in sorted(d.rglob('*')):
    # The original Windows package already contains the expanded THOMAS tree.
    if d.name=='06-final' and f.relative_to(d).parts[0]=='THOMAS': continue
    if f.is_file() and not any(x.startswith('.') for x in f.relative_to(d).parts):
     item=ZipInfo(f.relative_to(root/'assignments').as_posix(),(2026,1,1,0,0,0))
     z.writestr(item,f.read_bytes(),compress_type=ZIP_DEFLATED,compresslevel=5)
 return 'deliverables/'+target.name
def thumb(href,src,alt):
 return f'<a href="{href}">{img(src,alt)}</a>'
def notes(label,raw):
 return copy_heading(label,raw).replace('hidden>⧉','hidden>Copy Markdown')+markdown(raw.split('\n\n',1)[-1])
folders=[]
cards=''
for i,(slug,category,title,desc,summary,heading,info,links) in enumerate(PROJECTS,1):
 d=root/'assignments'/slug; folders.append(d)
 name=slug.split('-',1)[1]; page=name+'.html'; pre='../assignments/'+slug+'/'
 def url(v):return v if v.startswith('https://') else pre+v
 archive=package(name,[d])
 attachments=[(label,url(v)) for label,v in links]
 if i==3: attachments=[(f'Artwork {n:02}',pre+f'{n}.webp') for n in range(1,11)]+attachments
 direct=''.join('<li>'+link(v,label,False)+'</li>' for label,v in attachments)
 amts=['Essay and process PDFs','Listening room and source','10 artworks and process sheet','Trailer and process sheet','Roblox game and process sheet','Windows app and trailer']
 media=''
 strip=''
 if i==1:
  essay=(d/'essay.txt').read_text().strip().split('\n\n')
  media='<article class="prose"><h2>'+e(essay[0])+'</h2>'+''.join('<p>'+e(x)+'</p>' for x in essay[1:])+'</article>'
  strip=thumb(url(links[0][1]),'essay-preview.jpg','Open the original essay PDF')
 if i==3:
  media='<div class="gallery">'+''.join(f'<figure>{thumb(pre+str(n)+".webp",pre+str(n)+".webp",alt)}<figcaption>{e(alt)}</figcaption></figure>' for n,alt in enumerate(alts,1))+'</div>'
  strip=''.join(thumb(page+'#work',pre+str(n)+'.webp',alts[n-1]) for n in (1,4,7,10))
 if i==4:
  media=f'<video controls playsinline preload="metadata" poster="{pre}poster.jpg" src="{pre}Map_FrutigerAero_Trailer.mp4"></video>'
  strip=thumb(page+'#work',pre+'poster.jpg','Watch the Frutiger Aero trailer')
 if i==5:strip=thumb(pre+'process.webp',pre+'process.webp','Open the original Hyper Roadster project sheet')

 if i==1:
  visual=f'<a class="preview paper" href="{url(links[0][1])}"><small>Justin Fu · Essay excerpt</small><b>{e(essay[0])}</b><p>{e(essay[1])}</p></a>'
 elif i==2:
  visual=f'<a class="preview radio-print" href="{url(links[0][1])}" aria-label="Open the Abstract Radio listening room"><span class="disc" aria-hidden="true"></span><span>Jenzi<br><b>Abstract Radio</b></span></a>'
 elif i==3:
  visual=f'<a class="preview series-print" href="{page}#work">{img(pre+"1.webp",alts[0])}{img(pre+"10.webp",alts[9])}</a>'
 elif i==4:
  visual=f'<video class="preview film" controls playsinline preload="none" aria-label="Frutiger Aero Map Trailer" poster="{pre}poster.jpg" src="{pre}Map_FrutigerAero_Trailer.mp4"></video>'
 elif i==5:
  visual=f'<a class="preview game-sheet" href="{pre}process.webp">{img(pre+"process.webp","Justin’s original Hyper Roadster project presentation")}</a>'
 else:
  visual=f'<video class="preview film" controls playsinline preload="none" aria-label="THOMAS trailer" poster="{pre}trailer-poster.jpg" src="{pre}ThomasAssistant_Trailer.mp4"></video>'
  media=visual.replace('class="preview film" ', '').replace('preload="none"', 'preload="metadata"')
 cards+=f'<article class="project-pair">{visual}<div class="project-info"><p class="kicker">{i:02} / {e(category)}</p><h3>{e(title)}</h3><p>{e(desc)}</p>{link(page,"Open project")}'
 if attachments: cards+=f'<div class="files"><strong>{amts[i-1]}</strong><ul class="assets">{direct}</ul></div>'
 cards+='</div></article>'
 original=''
 if (d/'process.webp').is_file(): original=f'<figure class="evidence">{thumb(pre+"process.webp",pre+"process.webp","Original process sheet for "+title)}<figcaption>Original process sheet · select to view full size</figcaption></figure>'
 if i==1:original=link(pre+'JustinF_VingeEssayProcess.pdf','Open original process PDF')
 body=f'<p class="kicker">DDA500 / {i:02} / {e(category)}</p><h1>{e(title)}</h1><p class="lede">{e(desc)}</p><section id="work"><h2>{e(heading)}</h2><p>{e(info)}</p>{media}<div class="buttons">'+''.join(link(url(v),label) for label,v in links)+'</div></section>'
 body+='<section>'+notes('Process',(d/'PROCESS.md').read_text())+original+'</section><section class="brief">'+notes('About the project',(d/'BRIEF.md').read_text())+'</section>'
 body+=link(archive,'Download '+('app, trailer and project notes' if i==6 else 'assignment materials')+' (.zip)')+' '+link('index.html#work','Back to the project index')
 (SITE/page).write_text(shell(title,'',body))
package('semester',folders)
body='''<div class="mast"><span>Pratt Institute · Digital Arts</span><span>DDA500 / Fall 2026</span></div><div class="hero"><div class="intro"><p class="kicker">Justin Fu’s semester portfolio</p><h1>Creative<br>Practice <em>with AI</em></h1><p class="lede">Writing, images, moving pictures, and playable worlds. Six projects from a semester at Pratt.</p></div><a class="cover" href="image.html"><figure><img src="../assignments/03-image/9.webp" width="1672" height="941" style="aspect-ratio:auto;height:auto" alt="A robot shapes a golden sculpture among teal towers, with a microphone, record, and open sketchbook in the foreground."><figcaption><span>From <i>Can AI Make Art?</i></span><strong>View series</strong></figcaption></figure></a></div><section id="work"><div class="indexhead"><h2>Work &amp; files</h2><span>Projects 01–06</span></div><div class="index">'''+cards+'</div></section>'+link('deliverables/justin-fu-semester.zip','Download all available materials (.zip)')
(SITE/'index.html').write_text(shell('Creative Practice with AI','',body))
# Public root mirrors the gallery; its relative links target portfolio/ and assignments/.
home=(SITE/'index.html').read_text()
import re
home=re.sub(r'(href|src|poster)="(?!#|https?:)([^"]+)"',lambda m:m[1]+'="'+('' if m[2].startswith('../') else 'portfolio/')+m[2].removeprefix('../')+'"',home)
(root/'index.html').write_text(home)
out.mkdir(exist_ok=True)
for f in SITE.iterdir():
 if f.suffix in {'.html','.css','.js','.jpg'} or f.name=='deliverables':
  dest=out/'portfolio'/f.name;dest.parent.mkdir(parents=True,exist_ok=True)
  if f.is_dir():shutil.copytree(f,dest,dirs_exist_ok=True)
  else:shutil.copy2(f,dest)
shutil.copytree(root/'assignments',out/'assignments',dirs_exist_ok=True)
shutil.copy2(root/'index.html',out/'index.html')
# Keep previously published deep links usable.
for d in folders:
 page=d.name.split('-',1)[1]+'.html'
 (out/'assignments'/d.name/'index.html').write_text('<!doctype html><meta charset="utf-8"><meta http-equiv="refresh" content="0;url=../../portfolio/'+page+'"><a href="../../portfolio/'+page+'">Open project</a>')
