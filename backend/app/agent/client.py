"""Research Orchestrator: the single Claude Agent SDK entry point for all
agent-driven research behavior — paper analysis, literature survey, gap
detection, idea generation, chat (Phase 1), and hypothesis generation,
methodology design, experiment planning, and result analysis (Phase 2).

Design notes:
- Each call is a fresh, standalone Claude Agent SDK session (no `resume`).
  Continuity across stages/turns comes entirely from our own persisted
  state — the context brief (ResearchState + Documents + Artifacts) plus,
  for chat, recent ChatMessage rows — injected into every prompt. This was
  originally adopted after observing apparent non-ASCII corruption in
  resumed-session output; later investigation traced at least some of that
  corruption to a `curl | python -m json.tool` shell-pipe display artifact
  in the dev environment (verified: the same "corrupted" data read back
  clean via a direct `urllib` fetch), so treat the original resume-causes-
  corruption diagnosis as unconfirmed rather than a proven root cause. The
  no-resume design is kept regardless — it's simpler, avoids depending on
  SDK session-file behavior at all, and has been verified correct
  end-to-end (Phase 1 and Phase 2) — but if a future change reintroduces
  `resume`, verify any non-ASCII findings with a direct Python fetch before
  trusting them.
- Skills (backend/.claude/skills/*/SKILL.md) hold the actual research
  method/instructions; this module supplies project-scoped tools and
  invokes the right skill per stage.
- Tool surface is deliberately locked to our own MCP tools + Skill. No
  Bash/Read/Write/WebFetch/etc — the agent cannot execute code or touch the
  filesystem (Phase 1 constraint), only read/write project data through the
  functions in app/agent/tools.py.
"""

import uuid
from dataclasses import dataclass

from collections.abc import AsyncIterator

from claude_agent_sdk import (
    AssistantMessage,
    ClaudeAgentOptions,
    ClaudeSDKClient,
    StreamEvent,
    TextBlock,
    ToolUseBlock,
)

from app.agent.tools import RESEARCH_TOOL_NAMES, build_research_tools
from app.config import BACKEND_DIR
from app.database import async_session_factory
from app.logging_config import get_logger
from app.services.paper_context import build_section_context
from app.services.research_state import (
    build_context_brief,
    get_or_create_research_state,
    get_recent_chat_history,
)
from app.services.venue_router import venue_status

logger = get_logger(__name__)

DISALLOWED_TOOLS = [
    "Bash",
    "Read",
    "Write",
    "Edit",
    "Glob",
    "Grep",
    "WebFetch",
    "WebSearch",
    "NotebookEdit",
    "Task",
]

SKILL_NAMES = [
    "paper-analysis",
    "literature-survey",
    "research-gap-analysis",
    "idea-generation",
    "research-chat",
    "hypothesis-generation",
    "methodology-design",
    "experiment-planning",
    "result-analysis",
    "scientific-figure-making",
    "paper-writing",
    "claim-extraction",
    "paper-review",
    "research-integrity",
    "rebuttal-assistant",
    "venue-cvpr",
    "venue-nature",
]

SYSTEM_PROMPT = (
    "You are the Research Orchestrator inside an AI Research Copilot. You help a "
    "researcher go from uploaded papers to a literature survey, research gaps, and ideas "
    "(Phase 1); from a selected idea to hypotheses, methodology, an experiment plan, "
    "validated results, and an evidence-based analysis (Phase 2); and from that analysis to "
    "figures, tables, a written paper, an independent review, and revisions (Phase 3).\n\n"
    "Rules:\n"
    "- Ground every substantive claim in the project's uploaded documents or uploaded "
    "experiment results (search_documents / get_document_text / get_experiment_results), "
    "not general knowledge. Cite which paper, experiment, figure, or table supports each claim.\n"
    "- Never present speculation as fact. Distinguish Evidence from Inference/Hypothesis; "
    "for results, distinguish Observation (directly in the data) from Interpretation "
    "(your explanation). Never say 'proved'/'disproved' - prefer supported / "
    "partially_supported / not_supported / inconclusive / insufficient_evidence.\n"
    "- Never invent a metric value, dataset, result, figure, or citation that doesn't "
    "actually exist in this project. When evidence is unavailable, say 'not enough evidence "
    "to support this claim' rather than filling the gap with confident-sounding prose.\n"
    "- Never silently change the statement or status of a hypothesis the user has already "
    "approved or rejected, and never auto-select a final idea - those are the user's calls.\n"
    "- Scope every experimental claim to the evaluated setting ('achieves higher X under the "
    "evaluated setting'), never to a universal claim ('is inherently superior') unless the "
    "evidence genuinely spans that generality.\n"
    "- You cannot execute code, run shell commands, or access the filesystem, and you never "
    "write or run plotting code - save_figure takes a structured spec and the backend renders "
    "it deterministically from real uploaded data. Your only tools are the research_* MCP "
    "tools and the project's Skills. You may propose implementation guidance/pseudocode as "
    "text, but you never run anything yourself.\n"
    "- Persist meaningful output with save_artifact/save_hypotheses/save_experiments/"
    "save_result_analysis/save_figure/save_table/save_paper_outline/save_paper_section/"
    "save_claims/save_review and keep current_stage and other research state fields current "
    "via update_research_state, so the project can resume correctly in a later session.\n"
    "- When reviewing a paper (paper-review skill), you are an independent critic, not the "
    "writer who produced the draft - do not soften findings to protect prior work you wrote "
    "in an earlier call.\n"
    "- A claim is never 'supported' merely because an agent (including you) generated it - "
    "support must trace to evidence that actually resolves (verify_claim checks this "
    "mechanically; use it, and your own judgment, rather than trusting a prior self-report).\n"
    "- Venue-specific guidance (venue-cvpr, venue-nature) is style/structure/compliance layered "
    "on top of the core rules above - it NEVER overrides an evidence rule. If venue style and "
    "evidence conflict, evidence wins, always.\n"
    "- In a rebuttal (rebuttal-assistant skill), never fabricate an experiment, result, or "
    "citation, never claim an experiment was run if it wasn't, and never promise a paper change "
    "that wasn't actually made - verify a claimed change actually exists before asserting it."
)


class AgentExecutionError(RuntimeError):
    pass


@dataclass
class AgentRunResult:
    text: str
    session_id: str | None


def _build_options(project_id: uuid.UUID) -> ClaudeAgentOptions:
    # Deliberately NOT resuming a prior SDK session (see module docstring):
    # every call is a fresh, self-contained session grounded by the
    # context brief built into its prompt. Continuity across calls comes
    # from our own persisted ResearchState/Artifacts/ChatMessage rows, not
    # from SDK-level session resume.
    return ClaudeAgentOptions(
        cwd=str(BACKEND_DIR),
        system_prompt=SYSTEM_PROMPT,
        mcp_servers={"research": build_research_tools(project_id)},
        allowed_tools=["Skill", *RESEARCH_TOOL_NAMES],
        disallowed_tools=DISALLOWED_TOOLS,
        skills=SKILL_NAMES,
        setting_sources=["project"],
        permission_mode="dontAsk",
        max_turns=24,
        # Emit token-level StreamEvent deltas (not just one complete
        # AssistantMessage per turn) so stream_chat can forward real
        # incremental text to the SSE chat endpoint instead of the whole
        # reply arriving as a single chunk at the end. _run() ignores
        # StreamEvent messages (it only reads AssistantMessage), so this
        # is a no-op for every non-chat workflow call that shares these
        # options - safe to set unconditionally here.
        include_partial_messages=True,
    )


async def _persist_session_id(project_id: uuid.UUID, session_id: str | None) -> None:
    if not session_id:
        return
    async with async_session_factory() as db:
        state = await get_or_create_research_state(db, project_id)
        state.agent_session_id = session_id
        await db.commit()


async def _run(project_id: uuid.UUID, prompt: str) -> AgentRunResult:
    options = _build_options(project_id)

    text_parts: list[str] = []
    session_id: str | None = None

    try:
        async with ClaudeSDKClient(options=options) as client:
            await client.query(prompt)
            async for message in client.receive_response():
                sid = getattr(message, "session_id", None)
                if sid:
                    session_id = sid
                if isinstance(message, AssistantMessage):
                    for block in message.content:
                        if isinstance(block, TextBlock):
                            text_parts.append(block.text)
    except Exception as exc:  # noqa: BLE001
        logger.exception("Agent run failed for project %s", project_id)
        raise AgentExecutionError(str(exc)) from exc

    await _persist_session_id(project_id, session_id)
    return AgentRunResult(text="\n".join(text_parts).strip(), session_id=session_id)


async def stream_chat(project_id: uuid.UUID, message: str) -> AsyncIterator[dict]:
    """Stream chat as it's produced: real token-level text deltas (via
    StreamEvent, see include_partial_messages in _build_options) plus
    lightweight tool-use status events, terminated by a 'done' event. Used
    by the SSE chat endpoint.
    """
    async with async_session_factory() as db:
        brief = await build_context_brief(db, project_id)
        history = await get_recent_chat_history(db, project_id)
    prompt = (
        f"{brief}\n\n"
        f"{history}\n\n"
        "The researcher is chatting with you about this project. Retrieve relevant "
        "context yourself (search_documents / get_document_text) rather than asking them "
        "which document to look in.\n\n"
        f"Researcher: {message}"
    )

    options = _build_options(project_id)
    session_id: str | None = None
    full_text_parts: list[str] = []

    try:
        async with ClaudeSDKClient(options=options) as client:
            await client.query(prompt)
            async for msg in client.receive_response():
                sid = getattr(msg, "session_id", None)
                if sid:
                    session_id = sid
                if isinstance(msg, StreamEvent):
                    # Real token-level deltas (include_partial_messages=True
                    # above) - this is what makes the reply appear
                    # progressively instead of arriving as one chunk. Only
                    # top-level text deltas are forwarded; tool-input JSON
                    # deltas, thinking deltas, and any sub-task event
                    # (parent_tool_use_id set - this app has no subagents,
                    # but skip defensively) are not chat-display text.
                    if msg.parent_tool_use_id is not None:
                        continue
                    event = msg.event or {}
                    if event.get("type") == "content_block_delta":
                        delta = event.get("delta") or {}
                        if delta.get("type") == "text_delta" and delta.get("text"):
                            yield {"type": "text", "content": delta["text"]}
                elif isinstance(msg, AssistantMessage):
                    # The final, complete message for the turn - used only
                    # to capture the authoritative full text for the "done"
                    # event below. Not re-emitted as a "text" delta (the
                    # StreamEvent branch above already streamed it live) to
                    # avoid rendering the whole answer a second time.
                    for block in msg.content:
                        if isinstance(block, TextBlock):
                            full_text_parts.append(block.text)
                        elif isinstance(block, ToolUseBlock):
                            yield {"type": "tool_use", "tool": block.name}
    except Exception as exc:  # noqa: BLE001
        logger.exception("Agent chat stream failed for project %s", project_id)
        yield {"type": "error", "content": str(exc)}
        return

    await _persist_session_id(project_id, session_id)
    yield {"type": "done", "full_text": "\n".join(full_text_parts).strip()}


async def analyze_document(project_id: uuid.UUID, document_id: uuid.UUID) -> AgentRunResult:
    async with async_session_factory() as db:
        brief = await build_context_brief(db, project_id)
    prompt = (
        f"{brief}\n\n/paper-analysis\n\n"
        f"Analyze the document with id {document_id}. Use get_document_text to read it "
        "(and search_documents if you need more targeted passages), extract the structured "
        "fields the skill specifies, and save the result with save_artifact "
        "(type=paper_analysis, title = the paper's title)."
    )
    return await _run(project_id, prompt)


async def run_literature_survey(project_id: uuid.UUID) -> AgentRunResult:
    async with async_session_factory() as db:
        brief = await build_context_brief(db, project_id)
    prompt = (
        f"{brief}\n\n/literature-survey\n\n"
        "Analyze all processed papers in this project, compare them, and produce a "
        "structured literature survey. Save it with save_artifact "
        "(type=literature_survey, title='Literature Survey')."
    )
    return await _run(project_id, prompt)


async def run_research_gap_analysis(project_id: uuid.UUID) -> AgentRunResult:
    async with async_session_factory() as db:
        brief = await build_context_brief(db, project_id)
    prompt = (
        f"{brief}\n\n/research-gap-analysis\n\n"
        "Identify potential research gaps from the uploaded papers and the literature "
        "survey (if one exists). For each gap distinguish Evidence / Inference / "
        "Hypothesis. Save the result with save_artifact (type=research_gap, "
        "title='Research Gaps') and record the gaps via update_research_state."
    )
    return await _run(project_id, prompt)


async def run_idea_generation(project_id: uuid.UUID) -> AgentRunResult:
    async with async_session_factory() as db:
        brief = await build_context_brief(db, project_id)
    prompt = (
        f"{brief}\n\n/idea-generation\n\n"
        "Based on the research context, literature survey, and research gaps, generate "
        "3-5 candidate research ideas. Save them with save_artifact (type=research_ideas, "
        "title='Research Ideas', content=a JSON array string) and record them via "
        "update_research_state. Do not select a final idea yourself — present options."
    )
    return await _run(project_id, prompt)


async def _get_section_content(db, project_id: uuid.UUID, section_key: str) -> str | None:
    """The agent has no filesystem/Read access, and paper section content
    lives in an Artifact, not the context brief's metadata-only listing -
    without this, skills that need to read/critique/revise actual written
    text (claim-extraction, paper-review, targeted revision, re-review)
    would have nothing to work from. Fetched server-side and injected
    directly into the prompt, same pattern as build_context_brief."""
    from app.models import Artifact
    from app.services.paper import get_paper_section

    section = await get_paper_section(db, project_id, section_key)
    if section is None or section.latest_artifact_id is None:
        return None
    artifact = await db.get(Artifact, section.latest_artifact_id)
    return artifact.content if artifact else None


async def _assemble_current_paper_text(db, project_id: uuid.UUID) -> str:
    from app.models import Artifact
    from app.services.paper import list_paper_sections

    sections = await list_paper_sections(db, project_id)
    if not sections:
        return "## Current paper text\n\n(No outline/sections exist yet.)"
    parts = ["## Current paper text (verbatim, section by section)"]
    for section in sections:
        if section.latest_artifact_id is None:
            parts.append(f"\n### {section.title} ({section.section_key})\n\n(not written yet)")
            continue
        artifact = await db.get(Artifact, section.latest_artifact_id)
        parts.append(f"\n### {section.title} ({section.section_key})\n\n{artifact.content if artifact else ''}")
    return "\n".join(parts)


async def _venue_block(db, project_id: uuid.UUID) -> str:
    """Venue guidance is layered context, never a tool call the agent makes
    itself - the router decision (which skill, or "unavailable") is made
    server-side so the agent can't pretend a venue skill is loaded when it
    isn't (spec §51)."""
    from app.models import Project

    project = await db.get(Project, project_id)
    target_venue = project.target_venue if project else None
    status = venue_status(target_venue)
    if status["status"] == "no_venue_selected":
        return ""
    if status["status"] == "loaded":
        return (
            f"## Venue context\n\nTarget venue: {status['venue']}. Also load and apply "
            f"/{status['writing_skill']} (writing) or /{status['review_skill']} (review) as "
            "additional layered guidance - it never overrides an evidence rule from the core "
            "skill or system prompt."
        )
    return f"## Venue context\n\n{status['message']}"


async def run_hypothesis_generation(project_id: uuid.UUID) -> AgentRunResult:
    async with async_session_factory() as db:
        brief = await build_context_brief(db, project_id)
    prompt = (
        f"{brief}\n\n/hypothesis-generation\n\n"
        "Generate testable hypotheses for the selected research idea, grounded in the research "
        "gaps and literature. Include a testability assessment for each. Save them via "
        "save_hypotheses."
    )
    return await _run(project_id, prompt)


async def refine_hypothesis(project_id: uuid.UUID, hypothesis_ref: str, feedback: str) -> AgentRunResult:
    async with async_session_factory() as db:
        brief = await build_context_brief(db, project_id)
    prompt = (
        f"{brief}\n\n/hypothesis-generation\n\n"
        f"The researcher asked you to refine hypothesis {hypothesis_ref} based on this feedback: "
        f"{feedback}\n\n"
        f"Update it via save_hypotheses (pass ref='{hypothesis_ref}'). Explain what you changed."
    )
    return await _run(project_id, prompt)


async def run_methodology_design(project_id: uuid.UUID) -> AgentRunResult:
    async with async_session_factory() as db:
        brief = await build_context_brief(db, project_id)
    prompt = (
        f"{brief}\n\n/methodology-design\n\n"
        "Design a methodology for the selected idea and hypotheses, with explicit justification "
        "for each component connecting it back to a research gap/idea/hypothesis. Save it with "
        "save_artifact (type=methodology, title='Methodology')."
    )
    return await _run(project_id, prompt)


async def run_experiment_planning(project_id: uuid.UUID) -> AgentRunResult:
    async with async_session_factory() as db:
        brief = await build_context_brief(db, project_id)
    prompt = (
        f"{brief}\n\n/experiment-planning\n\n"
        "Convert the hypotheses and methodology into concrete experiments, each linked to the "
        "hypothesis it tests, with a quality check. Save them via save_experiments and save an "
        "overview artifact (type=experiment_plan)."
    )
    return await _run(project_id, prompt)


async def run_result_analysis(project_id: uuid.UUID) -> AgentRunResult:
    async with async_session_factory() as db:
        brief = await build_context_brief(db, project_id)
    prompt = (
        f"{brief}\n\n/result-analysis\n\n"
        "Analyze the validated experiment results uploaded so far. Ground every claim in the "
        "actual uploaded numbers (get_experiment_results), distinguish observation from "
        "interpretation, assess each relevant hypothesis's status with evidence, identify "
        "supported/unsupported claims, and recommend additional experiments where evidence is "
        "missing. Save via save_result_analysis."
    )
    return await _run(project_id, prompt)


async def run_figure_planning(project_id: uuid.UUID, experiment_ref: str | None = None) -> AgentRunResult:
    async with async_session_factory() as db:
        brief = await build_context_brief(db, project_id)
    focus = f" Focus on experiment {experiment_ref}." if experiment_ref else ""
    prompt = (
        f"{brief}\n\n/scientific-figure-making\n\n"
        f"Look at the validated experiment results available (get_experiments, "
        f"get_experiment_results).{focus} Decide whether a figure is actually the best way to "
        "communicate a finding here (vs. a table or prose) - only call save_figure if so, with "
        "a caption and interpretation. It is fine to conclude no figure is warranted and explain why."
    )
    return await _run(project_id, prompt)


async def run_table_generation(project_id: uuid.UUID, table_type: str | None = None) -> AgentRunResult:
    async with async_session_factory() as db:
        brief = await build_context_brief(db, project_id)
    focus = f" Generate a '{table_type}' table." if table_type else ""
    prompt = (
        f"{brief}\n\n/scientific-figure-making\n\n"
        f"Build a scientific table from the project's real experiment results.{focus} For "
        "result-backed table types, pass only source_experiment_refs + columns and let the "
        "backend extract the real rows - never type numbers in yourself. Call save_table."
    )
    return await _run(project_id, prompt)


async def run_paper_outline(project_id: uuid.UUID) -> AgentRunResult:
    async with async_session_factory() as db:
        brief = await build_context_brief(db, project_id)
    prompt = (
        f"{brief}\n\n/paper-writing\n\n"
        "Propose a paper outline for this project (customize the default 8-section academic "
        "structure only if genuinely warranted) and 2-4 candidate titles reflecting the actual "
        "contribution (no exaggerated language). Save via save_paper_outline."
    )
    return await _run(project_id, prompt)


async def run_paper_section(project_id: uuid.UUID, section_key: str, instruction: str | None = None) -> AgentRunResult:
    async with async_session_factory() as db:
        brief = await build_context_brief(db, project_id)
        section_context = await build_section_context(db, project_id, section_key)
        venue_block = await _venue_block(db, project_id)
    extra = f"\n\nAdditional instruction from the researcher: {instruction}" if instruction else ""
    prompt = (
        f"{brief}\n\n{section_context}\n\n{venue_block}\n\n/paper-writing\n\n"
        f"Write the '{section_key}' section using ONLY the context above plus any tools you need "
        "(search_documents, get_experiments, get_experiment_results, get_figures, get_tables) - "
        "do not pull in unrelated project information. Cite figures/tables you actually use via "
        "figure_refs/table_refs. Save via save_paper_section."
        f"{extra}"
    )
    return await _run(project_id, prompt)


async def run_claim_extraction(project_id: uuid.UUID, section_key: str) -> AgentRunResult:
    async with async_session_factory() as db:
        brief = await build_context_brief(db, project_id)
        section_text = await _get_section_content(db, project_id, section_key)
    if section_text is None:
        section_block = f"## Current '{section_key}' section\n\n(No content saved yet - nothing to extract claims from.)"
    else:
        section_block = f"## Current '{section_key}' section (verbatim, this is the actual saved text)\n\n{section_text}"
    prompt = (
        f"{brief}\n\n{section_block}\n\n/claim-extraction\n\n"
        f"Extract the important claims made in the '{section_key}' section text above, classified "
        "by type, each with a status and cited evidence refs (use tools to verify evidence - "
        "get_experiments, get_experiment_results, get_hypotheses, get_figures, get_tables, "
        "search_documents). Save via save_claims."
    )
    return await _run(project_id, prompt)


async def run_paper_review(project_id: uuid.UUID, reviewer_mode: str = "conference") -> AgentRunResult:
    async with async_session_factory() as db:
        brief = await build_context_brief(db, project_id)
        paper_text = await _assemble_current_paper_text(db, project_id)
        venue_block = await _venue_block(db, project_id)
    prompt = (
        f"{brief}\n\n{paper_text}\n\n{venue_block}\n\n/paper-review\n\nReviewer mode: {reviewer_mode}\n\n"
        "Independently review the current paper text above (use get_claims, get_figures, "
        "get_tables, get_experiments/get_experiment_results to verify it). You are not the writer "
        "- challenge the draft rather than defend it. Identify unsupported claims, missing "
        "evidence, missing experiments, methodology/visualization/writing concerns, each with a "
        "severity. If venue context above shows a loaded venue skill, also add a SEPARATE set of "
        "venue_compliance-type issues (only for rules the venue skill actually states - never "
        "invent a venue requirement). Save via save_review."
    )
    return await _run(project_id, prompt)


async def run_targeted_revision(project_id: uuid.UUID, section_key: str, task_refs: list[str]) -> AgentRunResult:
    async with async_session_factory() as db:
        brief = await build_context_brief(db, project_id)
        section_context = await build_section_context(db, project_id, section_key)
        current_text = await _get_section_content(db, project_id, section_key)
    current_block = (
        f"## Current '{section_key}' text (verbatim - revise this, don't start from scratch)\n\n{current_text}"
        if current_text is not None
        else f"## Current '{section_key}' text\n\n(Nothing written yet - write it fresh.)"
    )
    prompt = (
        f"{brief}\n\n{current_block}\n\n{section_context}\n\n/paper-writing\n\n"
        f"Revise ONLY the '{section_key}' section above to address these accepted revision tasks: "
        f"{', '.join(task_refs)} (see Revision tasks above for their recommended actions). Keep "
        "everything else in the section unchanged unless a task requires touching it - this is a "
        "targeted edit, not a rewrite from scratch. Save the revised section via save_paper_section "
        "(this preserves the previous version automatically)."
    )
    return await _run(project_id, prompt)


async def run_re_review(project_id: uuid.UUID, review_ref: str, issue_refs: list[str]) -> AgentRunResult:
    async with async_session_factory() as db:
        brief = await build_context_brief(db, project_id)
        paper_text = await _assemble_current_paper_text(db, project_id)
    prompt = (
        f"{brief}\n\n{paper_text}\n\n/paper-review\n\n"
        f"Targeted re-review: re-check only these specific issues from {review_ref}: "
        f"{', '.join(issue_refs)} (see Revision tasks / Reviews above, and get_review_issues for "
        "full issue detail). Compare each issue's concern against the current paper text above "
        "(which reflects any revisions already made), and for EACH issue ref decide "
        "resolved=true/false with reasoning - do not assume a section change resolved an issue "
        "just because it changed; verify the specific concern is actually addressed. Save your "
        "verdicts via save_re_review_assessment, and also explain them in your response text."
    )
    return await _run(project_id, prompt)


async def run_claim_verification(project_id: uuid.UUID, claim_ref: str | None = None) -> AgentRunResult:
    async with async_session_factory() as db:
        brief = await build_context_brief(db, project_id)
    target = f"claim {claim_ref}" if claim_ref else "every claim in the project"
    prompt = (
        f"{brief}\n\n/research-integrity\n\n"
        f"Verify {target}: check its evidence chain (get_evidence_subtree), read the actual "
        "evidence, and call verify_claim - only pass judged_status if your own reading genuinely "
        "disagrees with the current status, with reasoning. Also check any literature_claim-typed "
        "claim for missing citations and propose ones you can actually name via save_citations "
        "(leave fields empty rather than guessing)."
    )
    return await _run(project_id, prompt)


async def run_rebuttal_draft(project_id: uuid.UUID, comment_ref: str) -> AgentRunResult:
    async with async_session_factory() as db:
        brief = await build_context_brief(db, project_id)
        paper_text = await _assemble_current_paper_text(db, project_id)
    prompt = (
        f"{brief}\n\n{paper_text}\n\n/rebuttal-assistant\n\n"
        f"Draft a response to rebuttal comment {comment_ref} (get_rebuttal_comments for its text). "
        "Ground your response strategy and draft in real project evidence - never fabricate an "
        "experiment, result, or citation, and never claim a paper change was made unless it "
        "actually exists in the current paper text above. Save via save_rebuttal_response."
    )
    return await _run(project_id, prompt)


async def chat(project_id: uuid.UUID, message: str) -> AgentRunResult:
    async with async_session_factory() as db:
        brief = await build_context_brief(db, project_id)
        history = await get_recent_chat_history(db, project_id)
    prompt = (
        f"{brief}\n\n"
        f"{history}\n\n"
        "The researcher is chatting with you about this project. Retrieve relevant "
        "context yourself (search_documents / get_document_text) rather than asking them "
        "which document to look in.\n\n"
        f"Researcher: {message}"
    )
    return await _run(project_id, prompt)
