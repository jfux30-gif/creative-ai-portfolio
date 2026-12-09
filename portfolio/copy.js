function copyFromSelection(source, button) {
  source.hidden = false;
  source.focus({preventScroll: true});
  source.select();
  source.setSelectionRange(0, source.value.length);
  try {
    return document.execCommand('copy');
  } catch {
    return false;
  } finally {
    source.hidden = true;
    button.focus({preventScroll: true});
  }
}

for (const heading of document.querySelectorAll('.copy-heading')) {
  const button = heading.querySelector('.copy-button');
  const source = heading.querySelector('.copy-source');
  const status = heading.querySelector('.copy-status');
  const glyph = button.textContent;
  const title = button.title;
  let reset;
  button.hidden = false;
  button.addEventListener('click', async () => {
    let copied;
    try {
      await navigator.clipboard.writeText(source.value);
      copied = true;
    } catch {
      copied = copyFromSelection(source, button);
    }
    button.textContent = copied ? '✓' : '!';
    button.title = copied ? 'Copied' : 'Could not copy. Try again.';
    status.textContent = copied ? 'Markdown copied to clipboard.' : 'Could not copy Markdown.';
    clearTimeout(reset);
    reset = setTimeout(() => {
      button.textContent = glyph;
      button.title = title;
      status.textContent = '';
    }, 2200);
  });
}
