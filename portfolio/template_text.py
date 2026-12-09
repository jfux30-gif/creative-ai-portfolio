# Text formatting and Markdown copy controls from languel/portfolio-cpai.
import re
from html import escape
TOKEN = re.compile(r'\[([^\]\n]+)\]\((https?://[^\s)]+)\)|\*\*([^*]+)\*\*|`([^`]+)`')


def inline(text):
    result = []
    offset = 0
    for token in TOKEN.finditer(text):
        result.append(escape(text[offset:token.start()]))
        label, href, bold, code = token.groups()
        if href:
            result.append(f'<a href="{escape(href, quote=True)}">{escape(label)}</a>')
        elif bold:
            result.append(f'<strong>{escape(bold)}</strong>')
        else:
            result.append(f'<code>{escape(code)}</code>')
        offset = token.end()
    result.append(escape(text[offset:]))
    return "".join(result)

def markdown(text):
    parts = []
    for block in re.split(r'\n\s*\n', text.strip()):
        lines = block.splitlines()
        if all(line.startswith("- ") for line in lines):
            parts.append("<ul>" + "".join(f"<li>{inline(line[2:])}</li>" for line in lines) + "</ul>")
        elif len(lines) == 1 and re.match(r"^#{1,3} ", lines[0]):
            label = re.sub(r"^#{1,3} ", "", lines[0])
            parts.append(f"<h3>{inline(label)}</h3>")
        else:
            parts.append(f"<p>{inline(' '.join(lines))}</p>")
    return "\n".join(parts)


def copy_heading(title, source):
    return f"""<div class="copy-heading">
<h2>{title}</h2>
<button class="copy-button" type="button" aria-label="Copy {title.lower()} as Markdown" title="Copy {title.lower()} as Markdown" hidden>⧉</button>
<textarea class="copy-source" readonly hidden>{escape(source)}</textarea>
<span class="copy-status" role="status"></span>
</div>"""


