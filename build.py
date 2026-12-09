"""Build the semester portfolio. Edit projects.json and dist/assignments, then run python3 build.py."""
from pathlib import Path
from html import escape as e
import json
from zipfile import ZipFile, ZIP_DEFLATED
root=Path(__file__).resolve().parent
out=root/'dist'
projects=json.loads((root/'projects.json').read_text())
alts=['A loom weaves photographs, letters, and sheet music into a sunset tapestry.','A purple collage brings microphones, vinyl, a radio, and a sketchbook together.','A viewer faces a printed abstract work as a memory appears in their shadow.','A clay vessel and a translucent geometric vessel share a sunlit table.','A robot shapes a luminous spiral near an open sketchbook.','Light streams from notebook drawings into a glass chamber.','A figure touches a glass sphere above a reflected memory.','A small robot tends a glowing sculpture in a misty teal chamber.','A painted robot chamber with a microphone, record, and sketchbook.','Golden light reflects in water beneath monumental teal towers.']
def link(url,label): return f'<a class="button" href="{e(url,quote=True)}">{e(label)}</a>'
def img(src,alt): return f'<img src="{src}" alt="{e(alt,quote=True)}" loading="lazy">'
def shell(title,prefix,body):
 return f'''<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>{e(title)} · Justin Fu</title><link rel="stylesheet" href="{prefix}style.css"><body><a class="skip" href="#content">Skip to content</a><header><a href="{prefix}index.html"><b class="mark" aria-hidden="true">jf</b> Justin Fu</a><a href="{prefix}index.html#work">Browse projects</a></header><main id="content">{body}</main><footer>Justin Fu <span>DDA500 · Fall 2026</span></footer></body></html>'''
cards=''
for i,(slug,cat,title,desc,process,section,info,links) in enumerate(projects,1):
 folder=out/'assignments'/slug
 medium=['Essay','Web project','Image series','Short film','Roblox game','Desktop software'][i-1]
 tag='<span class="status">In progress</span>' if i==6 else ''
 cards+=f'<a class="entry" href="assignments/{slug}/index.html"><span class="num">{i:02}</span><span class="medium">{medium}</span><div><h3>{e(title)}</h3><p>{e(desc)}</p></div><span class="open">{tag}<span class="read">Open project</span></span></a>'
 media=''
 if i==3: media='<div class="gallery">'+''.join(f'<figure><a href="{n}.webp">{img(str(n)+".webp",alt)}</a><figcaption>{e(alt)}</figcaption></figure>' for n,alt in enumerate(alts,1))+'</div>'
 if i==4: media='<video controls playsinline preload="metadata" poster="poster.jpg" src="Map_FrutigerAero_Trailer.mp4"></video>'
 downloads=''
 if i<=5:
  archive=out/'downloads'/f'{slug}.zip'; archive.parent.mkdir(exist_ok=True)
  with ZipFile(archive,'w',ZIP_DEFLATED) as z:
   for f in sorted(folder.iterdir()):
    if f.is_file() and f.name!='index.html': z.write(f,f.name)
   z.writestr('PROJECT.md','# '+title+'\n\n'+desc+'\n\n'+info+'\n\n'+process+'\n\n'+'\n'.join(f'- {label}: {url}' for label,url in links))
  downloads=link('../../downloads/'+archive.name,'Download portfolio materials (.zip)')
 body=f'<p class="kicker">DDA500 / {i:02} / {cat}</p><h1>{e(title)}</h1><p class="lede">{e(desc)}</p><section><h2>{section}</h2><p>{e(info)}</p>{media}<div class="buttons">'+''.join(link(url,label) for label,url in links)+'</div></section><section><h2>'+('Development notes' if i==6 else 'Process')+'</h2><p>'+e(process)+'</p>'+downloads+'</section>'
 if i<len(projects): body+=link('../'+projects[i][0]+'/index.html','Next project · '+projects[i][2])
 (folder/'index.html').write_text(shell(title,'../../',body))
body='''<div class="mast"><span>Pratt Institute · Digital Arts</span><span>DDA500 / Fall 2026</span></div><div class="hero"><div class="intro"><p class="kicker">Justin Fu’s semester portfolio</p><h1>Creative<br>Practice <em>with AI</em></h1><p class="lede">Writing, images, moving pictures, and playable worlds. Six projects from a semester at Pratt.</p></div><a class="cover" href="assignments/03-image/index.html"><figure><img src="assignments/03-image/3.webp" alt="A gallery visitor casts a shadow that becomes a landscape with two figures beneath a tree."><figcaption><span>From <i>Can AI Make Art?</i></span><strong>View series</strong></figcaption></figure></a></div><section id="work"><div class="indexhead"><h2>Contents</h2><span>Projects 01–06</span></div><div class="index">'''+cards+'</div></section>'
(out/'index.html').write_text(shell('Creative Practice with AI','',body))
