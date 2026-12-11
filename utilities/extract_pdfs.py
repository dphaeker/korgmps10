"""Extract text from the Korg MPS-10 PDF manuals next to the originals."""
import os, glob
from pypdf import PdfReader

import mps10_settings as S

ROOT = S.korgmps10_dir()

pdfs = sorted(glob.glob(os.path.join(ROOT, '**', '*.pdf'), recursive=True))
for p in pdfs:
    try:
        r = PdfReader(p)
        pages = []
        for i, page in enumerate(r.pages, 1):
            txt = page.extract_text() or ''
            pages.append(f'===== page {i} =====\n{txt.strip()}\n')
        out = p[:-4] + '.txt'
        with open(out, 'w', encoding='utf-8') as f:
            f.write('\n'.join(pages))
        print(f'OK  {len(r.pages):3d} pages -> {os.path.basename(out)} ({os.path.getsize(out)//1024} KB)')
    except Exception as e:
        print(f'ERR {p}: {e}')
