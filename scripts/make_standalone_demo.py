#!/usr/bin/env python3
"""Build a zero-network, read-only HTML demo from the real compiled UI modules."""
from pathlib import Path
import re
ROOT=Path(__file__).resolve().parents[1]

def bundle(demo=True):
    result=[]
    for filename in ('messages.js','i18n.js','domain.js','icons.js','timeline.js','graph.js','demoArtwork.js','demo.js','bridge.js','viewer.js','period.js','baidu.js','storyIndex.js','storyLinks.js','storyEditor.js','imports.js','backups.js','correctionUI.js','app.js'):
        text=(ROOT/'dist'/filename).read_text(encoding='utf-8')
        text=re.sub(r'^import .*?;\s*$', '', text, flags=re.M)
        text=re.sub(r'\bexport (?=(?:async |const |function |let |class ))','',text)
        if filename=='bridge.js' and demo:
            text=re.sub(r"const isDemo = [^\n]+;",'const isDemo = true;',text)
        if filename=='app.js':
            if demo:
                text=re.sub(r'<button class="text-button" data-action="exit-demo">.*?</button>', '', text)
            text='const e=escapeHTML;\n'+text
        result.append(text)
    return '\n'.join(result)

def html_document(demo=True):
    markup=(ROOT/'public/index.html').read_text(encoding='utf-8')
    for name in ('style.css', 'experience.css', 'journeys.css'):
        css=(ROOT/'public'/name).read_text(encoding='utf-8')
        markup=markup.replace(f'<link rel="stylesheet" href="./{name}">','<style>'+css+'</style>')
    script=bundle(demo).replace('</script','<\\/script')
    return markup.replace('<script type="module" src="./app.js"></script>','<script type="module">'+script+'</script>')

if __name__=='__main__':
    path=ROOT/'Yorevia-visual-demo.html'
    path.write_text(html_document(),encoding='utf-8')
    print(path)
