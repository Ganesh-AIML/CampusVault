# Sample corpus sources

Synthetic documents for development and evaluation. **Sample: not an official TCET document.** Every person is fictional. Public facts used for realism are listed in `docs/TEST_DATA.md`; all rules, numbers and dates are invented unless that table says otherwise.

```
corpus/
├─ facts.md                 canonical shared facts; every document must agree with it
├─ global/<id>.md           admin uploads (global knowledge base)
└─ private/<owner>/<id>.md  one folder per fictional faculty member
```

`backend/scripts/generate_sample_docs.py` renders these into `data/sample_corpus/` (gitignored) as PDF, DOCX or image-only "scanned" PDF, stamps every page with the sample notice, and writes `manifest.json` (document id, file, sha256, section to page mapping). The golden question set refers to documents by `id` and to sections by number; page numbers come from the manifest.

## File format

```markdown
---
id: academic-rules-2026          # kebab-case, unique, same as the file name
title: Academic Rules and Regulations 2026
scope: global                    # global | private
owner: faculty_mehta             # private documents only
format: pdf                      # pdf | docx | scanned_pdf
doc_type: policy                 # policy | circular | calendar | syllabus | timetable | minutes | marks | plan | proposal | record | report | notes | request
issued_by: Office of the Dean, Academics
issued_on: 2026-06-15            # ISO date
---

# Academic Rules and Regulations 2026

Short opening paragraph (purpose, who it applies to, effective date).

## 1. Scope
Text...

### 1.1 Definitions
Text...
```

Rules:
1. Exactly one `#` heading (the title). Sections are `## N. Heading`, subsections `### N.M Heading`. Numbers are unique within a document; the golden set cites them.
2. Allowed Markdown: headings, paragraphs, `-` bullet lists, `1.` numbered lists (one level only), pipe tables, `**bold**`, `*italic*`. No images, HTML, code blocks, links or footnotes.
3. Do not write the sample notice yourself; the generator adds it to every page.
4. People: fictional names only, never real TCET staff or students. Emails use the reserved domain `@tcet.example`. Phones are internal extensions only (`Ext. 2104`). No real phone numbers.
5. Facts in `facts.md` must be used exactly as written. Anything else may be invented, but must be specific (numbers, dates, amounts, roles, committee names) and consistent inside the document.
6. Write like a real Indian college document: formal, specific, a little dry. Mix exact terms (ATKT, CL, OD, GeM, CO-PO) with plain-language explanations, so both keyword and semantic search get tested.
