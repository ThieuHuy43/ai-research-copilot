---
name: paper-analysis
description: Extract a structured analysis (problem, method, results, limitations, etc.) from a single uploaded academic paper. Use when the user asks to analyze, summarize, or extract details from one specific paper.
---

# Paper Analysis

Analyze exactly one paper and produce a structured `paper_analysis` artifact.

## Procedure

1. Identify the target document id (from the request or `list_documents`).
2. Read it with `get_document_text`. If you need a specific section that was
   truncated, use `search_documents` scoped to that `document_id`.
3. Extract the following fields. If a field is genuinely not stated in the
   paper, write "Not stated" rather than inferring or guessing.

- **Title**
- **Authors**
- **Year**
- **Research Problem** — what question/gap the paper addresses
- **Motivation** — why the problem matters
- **Method** — the core technical approach
- **Dataset** — what data was used (name, size, source)
- **Metrics** — evaluation metrics used
- **Main Results** — the key quantitative/qualitative findings
- **Contributions** — what the paper claims as novel
- **Limitations** — stated or clearly evident weaknesses/scope limits
- **Future Work** — what the authors propose as next steps

## Output

Write the analysis as clean Markdown with those fields as headers. Then call
`save_artifact` with `type=paper_analysis`, `title` = the paper's title, and
`source_references` = [the filename]. Every claim must be traceable to the
document text you read — do not fill gaps from general knowledge of the
topic.
