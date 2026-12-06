"""Render the trace markdown to a print-quality HTML for PDF conversion."""
import sys as _sys, pathlib as _p
_sys.path.insert(0, str(_p.Path(__file__).resolve().parents[1]))
import _bootstrap  # noqa: F401,E402  (repo root + src subpackages on sys.path)

import sys
from pathlib import Path

import markdown

SRC = Path(sys.argv[1])
OUT = Path(sys.argv[2])

CSS = """
@page { size: A4; margin: 18mm 16mm 20mm 16mm; }
body { font-family: "DejaVu Sans", "Liberation Sans", Arial, sans-serif;
       font-size: 10.2pt; line-height: 1.5; color: #16181d; max-width: 100%; }
h1 { font-size: 20pt; margin: 0 0 2mm 0; line-height: 1.2; color: #0d1117; }
h1 + h3 { font-size: 11pt; font-weight: 400; color: #555c66; margin: 0 0 6mm 0;
          border-bottom: 1.5pt solid #d8dde5; padding-bottom: 4mm; }
h2 { font-size: 13pt; margin: 8mm 0 2.5mm 0; color: #0d1117;
     border-bottom: 0.6pt solid #e3e7ee; padding-bottom: 1.2mm;
     page-break-after: avoid; }
h3 { font-size: 11pt; margin: 5mm 0 2mm 0; color: #23272f; page-break-after: avoid; }
p { margin: 0 0 2.6mm 0; }
ul, ol { margin: 0 0 2.8mm 0; padding-left: 6mm; }
li { margin-bottom: 1.2mm; }
strong { color: #0d1117; }
code { font-family: "DejaVu Sans Mono", monospace; font-size: 8.8pt;
       background: #f2f4f8; padding: 0.3mm 1mm; border-radius: 1mm; }
pre { background: #f6f8fa; border-left: 2.5pt solid #c9d1d9; padding: 2.5mm 3mm;
      font-size: 8.4pt; line-height: 1.42; overflow-x: auto;
      page-break-inside: avoid; margin: 0 0 3mm 0; }
pre code { background: none; padding: 0; font-size: 8.4pt; }
table { border-collapse: collapse; width: 100%; margin: 0 0 3.5mm 0;
        font-size: 8.9pt; page-break-inside: avoid; }
th { text-align: left; background: #eef1f6; border: 0.5pt solid #cfd6e0;
     padding: 1.4mm 2mm; font-weight: 600; }
td { border: 0.5pt solid #dde2ea; padding: 1.3mm 2mm; vertical-align: top; }
tr:nth-child(even) td { background: #fafbfc; }
hr { border: none; border-top: 0.6pt solid #dde2ea; margin: 5mm 0; }
blockquote { border-left: 2.5pt solid #c9d1d9; margin: 0 0 3mm 0;
             padding: 1mm 0 1mm 3mm; color: #444c56; }
a { color: #0b5cad; text-decoration: none; }
"""

md = markdown.Markdown(extensions=["tables", "fenced_code", "sane_lists", "toc"])
body = md.convert(SRC.read_text())

html = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<title>Tiered on-device runtime for airport service robots - measurement trace</title>
<style>{CSS}</style></head>
<body>{body}</body></html>"""

OUT.write_text(html)
print(f"wrote {OUT} ({len(html)} bytes)")
