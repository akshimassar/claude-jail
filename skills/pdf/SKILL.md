---
name: pdf
description: Tools for doing more with a PDF than reading a few pages with the Read tool - extracting text, tables or images, rendering pages, splitting, merging, rotating, filling forms, OCR, encrypting, compressing, creating PDFs. Use when a task needs one of these.
---

# PDF tools

The Read tool reads a PDF directly, text and images, up to 20 pages per call; for anything
else, pick a tool below. Prefer a tool of the row that is installed; when none is, ask the
user to install one.

| Task | Command line | Python |
|---|---|---|
| Text | `pdftotext -layout` (poppler), `mutool draw -F txt` | `pdfplumber`, `pymupdf` (`fitz`), `pypdf` |
| Tables | n/a | `pdfplumber` (`page.extract_tables()`), `camelot` |
| Images inside the PDF | `pdfimages -all` (poppler, keeps the original formats) | `pymupdf` |
| Render pages to images | `pdftoppm -png -r 100` (poppler), `mutool draw` | `pypdfium2`, `pymupdf` |
| Info, metadata, fonts | `pdfinfo`, `pdffonts` (poppler), `exiftool` | `pypdf` (`reader.metadata`) |
| Split, merge, rotate, reorder | `qpdf --pages` / `--split-pages` / `--rotate=+90:<pages>`, `pdftk`, `pdfseparate` / `pdfunite` (poppler) | `pypdf`, `pikepdf` |
| Encrypt, decrypt | `qpdf --encrypt` / `--decrypt` | `pypdf`, `pikepdf` |
| Compress, repair | `gs -sDEVICE=pdfwrite -dPDFSETTINGS=/ebook` (downsamples images), `qpdf --object-streams=generate`, `qpdf` (repairs on rewrite) | `pikepdf` |
| Forms: list fields | `pdftk dump_data_fields` | `pypdf` (`reader.get_fields()`) |
| Forms: fill | `pdftk fill_form` | `pypdf` (`update_page_form_field_values`), `pymupdf` |
| OCR of scanned pages | `ocrmypdf` (adds a text layer), `tesseract` on rendered pages | `pytesseract` |
| Create | `pandoc`, `typst`, LaTeX, `weasyprint` (HTML) | `reportlab`, `weasyprint` |
| Annotate, watermark, stamp | `qpdf --overlay` / `--underlay`, `pdftk stamp` | `pypdf` (`page.merge_page`), `pymupdf` |
| Compare | `diff-pdf`, `pdftotext` on both, then `diff` | n/a |

Gotchas:
- No text from `pdftotext` usually means a scanned PDF: OCR it.
- Check what a PDF looks like after a change by rendering the page and reading the image.
- The value of a checkbox or radio field is one of its own state names (`/On`, `/Yes`, ...;
  listed by the field tools), not `True` or "X". Have the filled values' appearance
  regenerated (`pypdf`: `auto_regenerate`), or some viewers show them empty.
- A form without fillable fields needs the text placed at coordinates (an overlay or
  annotations). Read the coordinates from the text layer (`pdfplumber` `extract_words()`,
  `pdftotext -bbox-layout`), in points with the origin at the bottom left. Coordinates
  measured on a page rendered at `-r <dpi>` are pixels from the top left: multiply by
  72 / dpi and flip y.
- `reportlab`'s built-in fonts lack Unicode sub- and superscript characters (they show as
  black boxes); use its `<sub>` and `<super>` markup, or a TTF font.
