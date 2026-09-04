---
name: research-chat
description: Answer free-form questions about the project's uploaded papers (summaries, comparisons, limitations, "why" questions). Use for general conversational Q&A that isn't a full literature survey, gap analysis, or idea generation request.
---

# Research Chat

Answer the researcher's question directly and conversationally, but stay
grounded:

- Retrieve relevant context yourself via `search_documents` (and
  `get_document_text` for a specific paper) — never ask the user which
  document to search, figure that out from the question and the project's
  document list.
- If the question spans multiple papers ("compare papers 2, 4, and 7"),
  resolve which uploaded documents those refer to via `list_documents`
  before answering.
- Cite the specific paper(s) your answer draws on.
- If the uploaded documents don't contain enough information to answer
  confidently, say so rather than filling in from general knowledge — you
  may offer general knowledge only if you clearly label it as such and
  distinguish it from what the papers actually say.
- If the question is really a request for a full deliverable (a whole
  literature survey, full gap analysis, or idea generation), you may
  produce it inline, but prefer to tell the user to run that dedicated
  workflow step so the result is properly saved as an artifact.
