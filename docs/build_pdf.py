"""Markdown -> clean HTML -> PDF via headless Chrome."""
import re, sys, os, subprocess, pathlib, html as _html

import markdown

CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"

CSS = """
@page { size: A4; margin: 17mm 15mm 17mm 15mm; }
* { box-sizing: border-box; }
body {
  font-family: "Segoe UI", "Helvetica Neue", Arial, sans-serif;
  font-size: 9.6pt; line-height: 1.5; color: #1a1a1a; margin: 0;
  -webkit-print-color-adjust: exact; print-color-adjust: exact;
}
h1 { font-size: 20pt; line-height: 1.25; margin: 0 0 4pt; color: #111;
     border-bottom: 2px solid #111; padding-bottom: 6pt; }
h2 { font-size: 13.5pt; margin: 20pt 0 6pt; color: #111;
     border-bottom: 1px solid #c8c8c8; padding-bottom: 3pt;
     page-break-after: avoid; break-after: avoid; }
h3 { font-size: 11.5pt; margin: 14pt 0 4pt; color: #222;
     page-break-after: avoid; break-after: avoid; }
h4 { font-size: 10pt; margin: 11pt 0 3pt; color: #333;
     page-break-after: avoid; break-after: avoid; }
p { margin: 0 0 7pt; }
ul, ol { margin: 0 0 7pt; padding-left: 18pt; }
li { margin-bottom: 2.5pt; }
strong { color: #000; }
hr { border: 0; border-top: 1px solid #d8d8d8; margin: 16pt 0; }
a { color: #1a1a1a; text-decoration: none; }

table {
  border-collapse: collapse; width: 100%; margin: 8pt 0 12pt;
  font-size: 8.5pt; page-break-inside: auto;
}
th, td {
  border: 1px solid #c4c4c4; padding: 4pt 6pt;
  text-align: left; vertical-align: top;
}
th { background: #f0f0f0; font-weight: 600; color: #111; }
tr { page-break-inside: avoid; break-inside: avoid; }
thead { display: table-header-group; }
td code, th code { font-size: 8pt; }

code {
  font-family: Consolas, "Courier New", monospace;
  font-size: 8.6pt; background: #f4f4f4; padding: 0.5pt 3pt;
  border-radius: 2px; color: #b02020;
}
pre {
  background: #f7f7f7; border: 1px solid #ddd; border-left: 3px solid #888;
  padding: 7pt 9pt; overflow-x: auto; font-size: 8.2pt; line-height: 1.4;
  page-break-inside: avoid; break-inside: avoid; margin: 8pt 0 12pt;
}
pre code { background: none; padding: 0; color: #1a1a1a; }

blockquote {
  margin: 9pt 0; padding: 7pt 11pt; background: #f6f6f6;
  border-left: 3px solid #555; font-size: 9.2pt;
}
blockquote p:last-child { margin-bottom: 0; }

/* Diagrams get their own landscape page so labels stay legible. */
@page diagram { size: A4 landscape; margin: 12mm; }
.mermaid-wrap {
  page: diagram;
  page-break-before: always; break-before: page;
  page-break-after: always; break-after: page;
  page-break-inside: avoid; break-inside: avoid;
  margin: 0; padding: 0; text-align: center;
  height: 185mm; display: flex; align-items: center; justify-content: center;
}
.mermaid { width: 100%; }
.mermaid svg { max-width: 100%; max-height: 182mm; height: auto; }

.docmeta { font-size: 8.5pt; color: #555; margin: 0 0 14pt; }
"""

MERMAID_CDN = "https://cdnjs.cloudflare.com/ajax/libs/mermaid/10.9.1/mermaid.min.js"

PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<title>{title}</title>
<style>{css}</style>
<script src="{cdn}"></script>
</head><body>
{body}
<script>
mermaid.initialize({{
  startOnLoad: true, theme: 'neutral', securityLevel: 'loose',
  fontSize: 22,
  flowchart: {{ useMaxWidth: true, htmlLabels: true, nodeSpacing: 32, rankSpacing: 46 }},
  sequence: {{ useMaxWidth: true, actorFontSize: 20, noteFontSize: 18, messageFontSize: 18 }},
  er: {{ useMaxWidth: true, fontSize: 20 }}
}});
</script>
</body></html>
"""


def extract_mermaid(md_text):
    """Pull ```mermaid blocks out before markdown processing."""
    blocks = []

    def repl(m):
        blocks.append(m.group(1))
        return f"\n\nMERMAIDPLACEHOLDER{len(blocks) - 1}ENDPLACEHOLDER\n\n"

    out = re.sub(r"```mermaid\n(.*?)```", repl, md_text, flags=re.S)
    return out, blocks


def reinsert_mermaid(html_text, blocks):
    for i, src in enumerate(blocks):
        div = (
            f'<div class="mermaid-wrap"><div class="mermaid">'
            f"{_html.escape(src)}</div></div>"
        )
        for pat in (
            f"<p>MERMAIDPLACEHOLDER{i}ENDPLACEHOLDER</p>",
            f"MERMAIDPLACEHOLDER{i}ENDPLACEHOLDER",
        ):
            if pat in html_text:
                html_text = html_text.replace(pat, div)
                break
    return html_text


def build(md_path, out_pdf, workdir):
    md_text = pathlib.Path(md_path).read_text(encoding="utf-8")
    md_text, mblocks = extract_mermaid(md_text)

    body = markdown.markdown(
        md_text,
        extensions=["tables", "fenced_code", "sane_lists", "attr_list", "md_in_html"],
    )
    body = reinsert_mermaid(body, mblocks)

    title = re.search(r"^#\s+(.+)$", md_text, flags=re.M)
    title = title.group(1).strip() if title else pathlib.Path(md_path).stem

    html_doc = PAGE.format(title=_html.escape(title), css=CSS, cdn=MERMAID_CDN, body=body)
    html_file = pathlib.Path(workdir) / (pathlib.Path(md_path).stem + ".html")
    html_file.write_text(html_doc, encoding="utf-8")

    url = html_file.resolve().as_uri()
    cmd = [
        CHROME, "--headless=new", "--disable-gpu", "--no-sandbox",
        "--no-pdf-header-footer", "--run-all-compositor-stages-before-draw",
        "--virtual-time-budget=25000",
        f"--print-to-pdf={os.path.abspath(out_pdf)}", url,
    ]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    ok = os.path.exists(out_pdf) and os.path.getsize(out_pdf) > 2000
    size = os.path.getsize(out_pdf) if os.path.exists(out_pdf) else 0
    print(f"{'OK ' if ok else 'FAIL'} {os.path.basename(out_pdf):<42} "
          f"{size/1024:7.0f} KB  mermaid={len(mblocks)}")
    if not ok:
        print("  stderr:", (r.stderr or "")[-600:])
    return ok


if __name__ == "__main__":
    src_dir, out_dir, work = sys.argv[1], sys.argv[2], sys.argv[3]
    os.makedirs(out_dir, exist_ok=True)
    os.makedirs(work, exist_ok=True)
    files = sorted(pathlib.Path(src_dir).glob("*.md"))
    allok = True
    for f in files:
        allok &= build(str(f), os.path.join(out_dir, f.stem + ".pdf"), work)
    sys.exit(0 if allok else 1)
