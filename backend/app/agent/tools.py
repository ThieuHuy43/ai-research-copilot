"""In-process MCP tools exposed to the Claude Agent SDK research orchestrator.

This is the ONLY way the agent touches project data or persists output —
it has no filesystem/Bash access (see client.py's ClaudeAgentOptions), so
this module is the full extent of what the agent can do to the system.
"""

import json
import uuid

from claude_agent_sdk import create_sdk_mcp_server, tool

from app.database import async_session_factory
from app.logging_config import get_logger
from app.models import (
    ARTIFACT_TYPES,
    CLAIM_TYPES,
    EXPERIMENT_STATUSES,
    EXPERIMENT_TYPES,
    FIGURE_TYPES,
    HYPOTHESIS_STATUSES,
    REBUTTAL_RESPONSE_STRATEGIES,
    REVIEW_ISSUE_SEVERITIES,
    REVIEW_ISSUE_TYPES,
    REVIEWER_MODES,
    STAGES,
    TABLE_TYPES,
    Artifact,
)
from app.services.analysis import save_result_analysis as _save_result_analysis
from app.services.artifact_versions import link_new_version as _link_new_version
from app.services.citations import list_citations as _list_citations, save_citation as _save_citation
from app.services.claims import list_claims as _list_claims, save_claims as _save_claims, verify_claim as _verify_claim
from app.services.evidence_graph import get_node_subtree as _get_node_subtree
from app.services.experiments import (
    get_experiment_by_ref,
    list_experiments as _list_experiments,
    list_results_for_experiment,
    upsert_experiment,
)
from app.services.figures import FigureGenerationError, list_figures as _list_figures, save_figure as _save_figure
from app.services.hypotheses import list_hypotheses as _list_hypotheses, upsert_hypothesis
from app.services.paper import (
    list_paper_sections as _list_paper_sections,
    save_paper_outline as _save_paper_outline,
    save_paper_section as _save_paper_section,
)
from app.services.research_state import build_context_brief, ensure_stable_ids, get_or_create_research_state
from app.services.retrieval import get_document_full_text, list_project_documents, search_project_chunks
from app.services.review import (
    apply_re_review as _apply_re_review,
    list_review_issues as _list_review_issues,
    save_review as _save_review,
)
from app.services.rebuttal import (
    list_rebuttal_comments as _list_rebuttal_comments,
    save_response as _save_rebuttal_response,
)
from app.services.revision import list_revision_tasks as _list_revision_tasks
from app.services.staleness import compute_staleness as _compute_staleness
from app.services.tables import TableGenerationError, list_tables as _list_tables, save_table as _save_table

logger = get_logger(__name__)

MAX_DOCUMENT_CHARS = 24000


def _text(payload: str) -> dict:
    return {"content": [{"type": "text", "text": payload}]}


def build_research_tools(project_id: uuid.UUID):
    """Create a fresh set of project-scoped tools for one agent run."""

    @tool(
        "search_documents",
        "Semantic search over the project's uploaded (and processed) papers. Returns the most "
        "relevant passages with their source document, page, and section so findings can be cited.",
        {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "What to search for"},
                "top_k": {"type": "integer", "description": "Number of passages to return (default 8)"},
                "document_id": {
                    "type": "string",
                    "description": "Optional: restrict search to a single document id",
                },
            },
            "required": ["query"],
        },
    )
    async def search_documents(args: dict) -> dict:
        async with async_session_factory() as db:
            doc_id = uuid.UUID(args["document_id"]) if args.get("document_id") else None
            results = await search_project_chunks(
                db, project_id, args["query"], top_k=int(args.get("top_k") or 8), document_id=doc_id
            )
        if not results:
            return _text("No relevant passages found. The project may have no processed documents yet.")
        return _text(json.dumps(results, indent=2))

    @tool(
        "list_documents",
        "List all documents uploaded to this project with their processing status and any "
        "extracted metadata (title guess, page count).",
        {"type": "object", "properties": {}},
    )
    async def list_documents(_args: dict) -> dict:
        async with async_session_factory() as db:
            docs = await list_project_documents(db, project_id)
        payload = [
            {
                "document_id": str(d.id),
                "filename": d.filename,
                "file_type": d.file_type,
                "status": d.processing_status,
                "metadata": d.extracted_metadata,
            }
            for d in docs
        ]
        return _text(json.dumps(payload, indent=2))

    @tool(
        "get_document_text",
        "Fetch the (possibly truncated) full extracted text of one document by id, for close "
        "reading of a single paper. Prefer search_documents for targeted lookups across many papers.",
        {
            "type": "object",
            "properties": {"document_id": {"type": "string", "description": "Document id"}},
            "required": ["document_id"],
        },
    )
    async def get_document_text(args: dict) -> dict:
        async with async_session_factory() as db:
            text = await get_document_full_text(db, uuid.UUID(args["document_id"]))
        if not text:
            return _text("No text found for this document id (it may not be processed yet).")
        truncated = len(text) > MAX_DOCUMENT_CHARS
        text = text[:MAX_DOCUMENT_CHARS]
        if truncated:
            text += "\n\n[...truncated. Use search_documents for specific sections beyond this point...]"
        return _text(text)

    @tool(
        "save_artifact",
        "Persist a research artifact (the durable output of your analysis) so it survives "
        "beyond this conversation and appears in the project's Artifacts panel.",
        {
            "type": "object",
            "properties": {
                "type": {
                    "type": "string",
                    "enum": ARTIFACT_TYPES,
                },
                "title": {"type": "string"},
                "content": {
                    "type": "string",
                    "description": "Markdown for narrative artifact types (paper_analysis, "
                    "literature_survey, research_gap, methodology, experiment_plan, result_analysis, "
                    "experiment_recommendation); a JSON string (array of objects) for research_ideas.",
                },
                "source_references": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Document filenames or ids this artifact draws on",
                },
            },
            "required": ["type", "title", "content"],
        },
    )
    async def save_artifact(args: dict) -> dict:
        async with async_session_factory() as db:
            artifact = Artifact(
                project_id=project_id,
                type=args["type"],
                title=args["title"],
                content=args["content"],
                source_references=args.get("source_references") or [],
            )
            await _link_new_version(db, artifact, change_reason="Regenerated")
            db.add(artifact)
            await db.commit()
            await db.refresh(artifact)
        logger.info("Saved artifact %s (%s, v%d) for project %s", artifact.id, artifact.type, artifact.version, project_id)
        version_note = f", v{artifact.version} (supersedes an earlier version)" if artifact.version > 1 else ""
        return _text(f"Saved artifact '{artifact.title}' (id={artifact.id}, type={artifact.type}{version_note}).")

    @tool(
        "update_research_state",
        "Update the project's persistent research state. Only pass fields that changed. Use this "
        "to advance current_stage, record the emerging research context/problem, log gaps/ideas/"
        "open questions as you identify them — this is what lets the project resume in a later session.",
        {
            "type": "object",
            "properties": {
                "current_stage": {"type": "string", "enum": STAGES},
                "research_context": {"type": "string"},
                "research_problem": {"type": "string"},
                "research_gaps": {"type": "array", "items": {"type": "object"}},
                "research_ideas": {"type": "array", "items": {"type": "object"}},
                "open_questions": {"type": "array", "items": {"type": "string"}},
            },
        },
    )
    async def update_research_state(args: dict) -> dict:
        async with async_session_factory() as db:
            state = await get_or_create_research_state(db, project_id)
            for field in (
                "current_stage",
                "research_context",
                "research_problem",
                "research_gaps",
                "research_ideas",
                "open_questions",
            ):
                if field not in args or args[field] is None:
                    continue
                value = args[field]
                if field == "research_gaps":
                    value = ensure_stable_ids(value, "GAP")
                elif field == "research_ideas":
                    value = ensure_stable_ids(value, "IDEA")
                setattr(state, field, value)
            await db.commit()
        return _text("Research state updated.")

    @tool(
        "get_research_state",
        "Read the current project research state: stage, documents, artifacts, gaps, ideas, "
        "open questions. Call this first if you're unsure what has already been established.",
        {"type": "object", "properties": {}},
    )
    async def get_research_state(_args: dict) -> dict:
        async with async_session_factory() as db:
            brief = await build_context_brief(db, project_id)
        return _text(brief)

    _hypothesis_item_schema = {
        "type": "object",
        "properties": {
            "ref": {
                "type": "string",
                "description": "Omit to create a new hypothesis; pass an existing ref (e.g. 'H1') to update it.",
            },
            "statement": {"type": "string"},
            "motivation": {"type": "string"},
            "assumptions": {"type": "array", "items": {"type": "string"}},
            "independent_variables": {"type": "array", "items": {"type": "string"}},
            "dependent_variables": {"type": "array", "items": {"type": "string"}},
            "conditions": {"type": "string"},
            "expected_outcome": {"type": "string"},
            "potential_failure_scenario": {"type": "string"},
            "status": {"type": "string", "enum": HYPOTHESIS_STATUSES},
            "testability_notes": {
                "type": "string",
                "description": "Your testability assessment: is it measurable, is there a clear "
                "independent/dependent variable, can the proposed experiment isolate the effect?",
            },
            "source": {
                "type": "object",
                "description": "{type: 'agent_generated', based_on: ['GAP-1', 'IDEA-2']}",
            },
        },
    }

    @tool(
        "save_hypotheses",
        "Create or update research hypotheses (pass ref to update an existing one, omit it to create "
        "a new one). Never silently change the statement/status of a hypothesis the user has already "
        "approved or rejected - if you need to, say so in your response and ask the user first.",
        {
            "type": "object",
            "properties": {"hypotheses": {"type": "array", "items": _hypothesis_item_schema}},
            "required": ["hypotheses"],
        },
    )
    async def save_hypotheses(args: dict) -> dict:
        saved, warnings = [], []
        async with async_session_factory() as db:
            for item in args["hypotheses"]:
                hyp, w = await upsert_hypothesis(db, project_id, item, actor="agent")
                saved.append({"ref": hyp.ref, "statement": hyp.statement, "status": hyp.status})
                warnings.extend(w)
        payload = {"saved": saved, "warnings": warnings}
        return _text(json.dumps(payload, indent=2))

    @tool(
        "get_hypotheses",
        "List all hypotheses for this project with their full detail (statement, variables, status, "
        "testability notes).",
        {"type": "object", "properties": {}},
    )
    async def get_hypotheses(_args: dict) -> dict:
        async with async_session_factory() as db:
            hyps = await _list_hypotheses(db, project_id)
        payload = [
            {
                "ref": h.ref,
                "statement": h.statement,
                "motivation": h.motivation,
                "independent_variables": h.independent_variables,
                "dependent_variables": h.dependent_variables,
                "expected_outcome": h.expected_outcome,
                "status": h.status,
                "testability_notes": h.testability_notes,
                "source": h.source,
            }
            for h in hyps
        ]
        return _text(json.dumps(payload, indent=2) if payload else "No hypotheses yet.")

    @tool(
        "save_experiments",
        "Create or update experiment plan entries (pass ref e.g. 'EXP-001' to update, omit to "
        "create). Link each experiment to the hypothesis ref(s) it tests via hypothesis_refs. Only "
        "propose experiments actually relevant to the hypotheses - not every possible category.",
        {
            "type": "object",
            "properties": {
                "experiments": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "ref": {"type": "string"},
                            "title": {"type": "string"},
                            "objective": {"type": "string"},
                            "hypothesis_refs": {"type": "array", "items": {"type": "string"}},
                            "type": {"type": "string", "enum": EXPERIMENT_TYPES},
                            "dataset": {"type": "string"},
                            "baselines": {"type": "array", "items": {"type": "string"}},
                            "variables": {"type": "object"},
                            "controlled_variables": {"type": "object"},
                            "metrics": {"type": "array", "items": {"type": "string"}},
                            "configuration": {"type": "object"},
                            "expected_observation": {"type": "string"},
                            "quality_check_notes": {
                                "type": "string",
                                "description": "Your quality check: does this isolate the intended "
                                "effect, are baselines/metrics appropriate, what confounders exist?",
                            },
                            "status": {"type": "string", "enum": EXPERIMENT_STATUSES},
                        },
                        "required": ["title"],
                    },
                }
            },
            "required": ["experiments"],
        },
    )
    async def save_experiments(args: dict) -> dict:
        saved, warnings = [], []
        async with async_session_factory() as db:
            for item in args["experiments"]:
                exp, w = await upsert_experiment(db, project_id, item)
                saved.append({"ref": exp.ref, "title": exp.title, "status": exp.status})
                warnings.extend(w)
        return _text(json.dumps({"saved": saved, "warnings": warnings}, indent=2))

    @tool(
        "get_experiments",
        "List all experiments for this project: objective, linked hypotheses, status, and how many "
        "results have been uploaded for each.",
        {"type": "object", "properties": {}},
    )
    async def get_experiments(_args: dict) -> dict:
        async with async_session_factory() as db:
            exps = await _list_experiments(db, project_id)
            payload = []
            for e in exps:
                results = await list_results_for_experiment(db, e.id)
                payload.append(
                    {
                        "ref": e.ref,
                        "title": e.title,
                        "objective": e.objective,
                        "hypothesis_refs": e.hypothesis_refs,
                        "type": e.type,
                        "metrics": e.metrics,
                        "status": e.status,
                        "result_count": len(results),
                        "result_validation_statuses": [r.validation_status for r in results],
                    }
                )
        return _text(json.dumps(payload, indent=2) if payload else "No experiments yet.")

    @tool(
        "get_experiment_results",
        "Fetch the actual uploaded result data (parsed rows) and validation status for one "
        "experiment, by ref. Use this to ground your analysis in the real numbers - never invent "
        "metric values.",
        {
            "type": "object",
            "properties": {"experiment_ref": {"type": "string"}},
            "required": ["experiment_ref"],
        },
    )
    async def get_experiment_results(args: dict) -> dict:
        async with async_session_factory() as db:
            exp = await get_experiment_by_ref(db, project_id, args["experiment_ref"])
            if exp is None:
                return _text(f"No experiment with ref '{args['experiment_ref']}'.")
            results = await list_results_for_experiment(db, exp.id)
            if not results:
                return _text(f"No results uploaded yet for {exp.ref}.")
            payload = [
                {
                    "result_id": str(r.id),
                    "filename": r.filename,
                    "validation_status": r.validation_status,
                    "validation_messages": r.validation_messages,
                    "schema": r.detected_schema,
                    "rows": r.raw_data[:200],
                    "row_count": len(r.raw_data),
                }
                for r in results
            ]
        return _text(json.dumps(payload, indent=2))

    @tool(
        "save_result_analysis",
        "Persist a result analysis: observations (directly supported by data), interpretations "
        "(reasonable explanation, not yet established), hypothesis assessments (status + reasoning "
        "+ which experiments provide the evidence), supported/unsupported claims, and recommended "
        "additional experiments. Creates a result_analysis artifact and updates each assessed "
        "hypothesis's status. Never use 'proved'/'disproved' - use supported / partially_supported / "
        "not_supported / inconclusive / insufficient_evidence.",
        {
            "type": "object",
            "properties": {
                "experiment_refs": {"type": "array", "items": {"type": "string"}},
                "observations": {"type": "array", "items": {"type": "string"}},
                "interpretations": {"type": "array", "items": {"type": "string"}},
                "hypothesis_assessments": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "hypothesis_ref": {"type": "string"},
                            "status": {
                                "type": "string",
                                "enum": [
                                    "supported",
                                    "partially_supported",
                                    "not_supported",
                                    "inconclusive",
                                    "insufficient_evidence",
                                ],
                            },
                            "reasoning": {"type": "string"},
                            "evidence_experiment_refs": {"type": "array", "items": {"type": "string"}},
                        },
                        "required": ["hypothesis_ref", "status", "reasoning"],
                    },
                },
                "supported_claims": {"type": "array", "items": {"type": "string"}},
                "unsupported_claims": {"type": "array", "items": {"type": "string"}},
                "recommended_experiments": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "title": {"type": "string"},
                            "purpose": {"type": "string"},
                            "metrics": {"type": "array", "items": {"type": "string"}},
                        },
                    },
                },
            },
            "required": ["experiment_refs", "observations"],
        },
    )
    async def save_result_analysis(args: dict) -> dict:
        async with async_session_factory() as db:
            analysis, warnings = await _save_result_analysis(db, project_id, args)
        payload = {"analysis_id": str(analysis.id), "warnings": warnings}
        return _text(json.dumps(payload, indent=2))

    @tool(
        "save_figure",
        "Generate a scientific figure from an experiment's uploaded results. You supply the "
        "structured spec (chart type, which fields to plot); the backend renders it deterministically "
        "from the real data - you never write or execute plotting code. Only call this after judging "
        "a figure is actually the right way to communicate the finding (vs. a table or prose) - see "
        "the scientific-figure-making skill for that judgment.",
        {
            "type": "object",
            "properties": {
                "title": {"type": "string"},
                "purpose": {"type": "string", "description": "What research question this figure answers"},
                "research_question": {"type": "string"},
                "source_experiment_ref": {"type": "string", "description": "e.g. 'EXP-001'"},
                "source_result_id": {"type": "string", "description": "Optional: specific result id; defaults to the latest uploaded result for the experiment"},
                "visualization_type": {"type": "string", "enum": FIGURE_TYPES},
                "x_field": {"type": "string", "description": "Column name for the x-axis / category"},
                "y_field": {"type": "string", "description": "Column name for the metric plotted"},
                "series_field": {"type": "string", "description": "Optional column name to group/color by (e.g. method)"},
                "x_label": {"type": "string"},
                "y_label": {"type": "string"},
                "caption": {"type": "string", "description": "Scientific caption: what's shown, compared, and the main observable trend. No unsupported causal claims."},
                "interpretation": {
                    "type": "object",
                    "properties": {
                        "observation": {"type": "string"},
                        "interpretation": {"type": "string"},
                        "limitations": {"type": "string"},
                        "potential_conclusion": {"type": "string"},
                    },
                },
                "notes": {"type": "string"},
            },
            "required": ["title", "source_experiment_ref", "visualization_type", "x_field", "y_field"],
        },
    )
    async def save_figure(args: dict) -> dict:
        async with async_session_factory() as db:
            try:
                figure, warnings = await _save_figure(db, project_id, args)
            except FigureGenerationError as exc:
                return _text(f"Could not generate figure: {exc}")
        payload = {"ref": figure.ref, "title": figure.title, "warnings": warnings}
        return _text(json.dumps(payload, indent=2))

    @tool(
        "get_figures",
        "List all figures generated for this project so far, including whether each is stale "
        "(needs_update) because newer results were uploaded since it was generated.",
        {"type": "object", "properties": {}},
    )
    async def get_figures(_args: dict) -> dict:
        async with async_session_factory() as db:
            figures = await _list_figures(db, project_id)
        payload = [
            {
                "ref": f.ref, "title": f.title, "type": f.visualization_type,
                "source_experiment_ref": f.source_experiment_ref, "status": f.status,
            }
            for f in figures
        ]
        return _text(json.dumps(payload, indent=2) if payload else "No figures yet.")

    @tool(
        "save_table",
        "Generate a scientific table. For main_results/ablation/complexity tables, pass "
        "source_experiment_refs + columns (must exist in those results' data) and the backend "
        "extracts the actual rows - never type in numbers yourself for these. For dataset_stats/"
        "hyperparameter tables (not backed by uploaded CSVs), pass rows sourced only from real "
        "project data (experiment dataset/configuration fields).",
        {
            "type": "object",
            "properties": {
                "title": {"type": "string"},
                "table_type": {"type": "string", "enum": TABLE_TYPES},
                "source_experiment_refs": {"type": "array", "items": {"type": "string"}},
                "columns": {"type": "array", "items": {"type": "string"}},
                "rows": {
                    "type": "array",
                    "items": {"type": "object"},
                    "description": "Only used for dataset_stats/hyperparameter tables; ignored for result-backed types.",
                },
            },
            "required": ["title", "table_type"],
        },
    )
    async def save_table(args: dict) -> dict:
        async with async_session_factory() as db:
            try:
                table, warnings = await _save_table(db, project_id, args)
            except TableGenerationError as exc:
                return _text(f"Could not generate table: {exc}")
        return _text(json.dumps({"ref": table.ref, "title": table.title, "warnings": warnings}, indent=2))

    @tool(
        "get_tables",
        "List all tables generated for this project so far.",
        {"type": "object", "properties": {}},
    )
    async def get_tables(_args: dict) -> dict:
        async with async_session_factory() as db:
            tables = await _list_tables(db, project_id)
        payload = [{"ref": t.ref, "title": t.title, "type": t.table_type} for t in tables]
        return _text(json.dumps(payload, indent=2) if payload else "No tables yet.")

    @tool(
        "save_paper_outline",
        "Save/update the paper's structure: a Markdown outline plus an ordered list of sections "
        "(section_key + title). Customize the default 8-section structure only if the research "
        "genuinely calls for it.",
        {
            "type": "object",
            "properties": {
                "markdown": {"type": "string"},
                "sections": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {"section_key": {"type": "string"}, "title": {"type": "string"}},
                        "required": ["section_key", "title"],
                    },
                },
                "title_candidates": {"type": "array", "items": {"type": "string"}},
            },
        },
    )
    async def save_paper_outline(args: dict) -> dict:
        async with async_session_factory() as db:
            artifact, warnings = await _save_paper_outline(db, project_id, args)
        return _text(json.dumps({"artifact_id": str(artifact.id), "warnings": warnings}, indent=2))

    @tool(
        "save_paper_section",
        "Write or rewrite one paper section. Always creates a new version (the previous content "
        "is preserved, never destroyed) - use this for the initial draft AND for any later revision "
        "of the same section_key. Cite the figures/tables actually used via figure_refs/table_refs.",
        {
            "type": "object",
            "properties": {
                "section_key": {"type": "string"},
                "content": {"type": "string", "description": "Markdown content of the section"},
                "figure_refs": {"type": "array", "items": {"type": "string"}},
                "table_refs": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["section_key", "content"],
        },
    )
    async def save_paper_section(args: dict) -> dict:
        async with async_session_factory() as db:
            artifact, section = await _save_paper_section(
                db, project_id, args["section_key"], args["content"],
                figure_refs=args.get("figure_refs"), table_refs=args.get("table_refs"),
            )
        return _text(json.dumps({"artifact_id": str(artifact.id), "section_key": section.section_key, "status": section.status}, indent=2))

    @tool(
        "get_paper_sections",
        "List every paper section slot with its status and which figures/tables it cites.",
        {"type": "object", "properties": {}},
    )
    async def get_paper_sections(_args: dict) -> dict:
        async with async_session_factory() as db:
            sections = await _list_paper_sections(db, project_id)
        payload = [
            {"section_key": s.section_key, "title": s.title, "status": s.status, "figure_refs": s.figure_refs, "table_refs": s.table_refs}
            for s in sections
        ]
        return _text(json.dumps(payload, indent=2) if payload else "No outline yet - call save_paper_outline first.")

    @tool(
        "save_claims",
        "Extract and persist claims made in a paper section, each classified by type, with a "
        "status and cited evidence. A claim marked supported/partially_supported with no evidence "
        "will be downgraded to needs_evidence automatically - always cite real evidence refs "
        "(experiment/result/hypothesis/document refs) or use a lower-confidence status.",
        {
            "type": "object",
            "properties": {
                "section_key": {"type": "string"},
                "claims": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "ref": {"type": "string", "description": "Omit to create new, pass e.g. 'C001' to update"},
                            "text": {"type": "string"},
                            "claim_type": {"type": "string", "enum": CLAIM_TYPES},
                            "status": {
                                "type": "string",
                                "enum": ["supported", "partially_supported", "unsupported", "inferred", "hypothetical", "needs_evidence"],
                            },
                            "evidence": {
                                "type": "array",
                                "items": {
                                    "type": "object",
                                    "properties": {"type": {"type": "string"}, "ref": {"type": "string"}},
                                },
                            },
                            "reasoning": {"type": "string"},
                        },
                        "required": ["text", "claim_type", "status"],
                    },
                },
            },
            "required": ["section_key", "claims"],
        },
    )
    async def save_claims(args: dict) -> dict:
        async with async_session_factory() as db:
            saved, warnings = await _save_claims(db, project_id, args["section_key"], args["claims"])
        payload = {"saved": [{"ref": c.ref, "status": c.status} for c in saved], "warnings": warnings}
        return _text(json.dumps(payload, indent=2))

    @tool(
        "get_claims",
        "List claims for this project (optionally filtered by paper section) with status and evidence.",
        {"type": "object", "properties": {"section_key": {"type": "string"}}},
    )
    async def get_claims(args: dict) -> dict:
        async with async_session_factory() as db:
            claims = await _list_claims(db, project_id, args.get("section_key"))
        payload = [
            {"ref": c.ref, "text": c.text, "claim_type": c.claim_type, "status": c.status, "evidence": c.evidence}
            for c in claims
        ]
        return _text(json.dumps(payload, indent=2) if payload else "No claims yet.")

    @tool(
        "save_review",
        "Submit an independent critical review of the current paper draft. You are not the writer "
        "- challenge the draft. Provide issues with type/severity/description/affected_ref/"
        "recommended_action; a deterministic consistency check (dangling references, numeric "
        "mismatches against uploaded results) is merged in automatically.",
        {
            "type": "object",
            "properties": {
                "reviewer_mode": {"type": "string", "enum": REVIEWER_MODES},
                "summary": {"type": "string"},
                "strengths": {"type": "array", "items": {"type": "string"}},
                "overall_assessment": {"type": "string"},
                "issues": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "type": {"type": "string", "enum": REVIEW_ISSUE_TYPES},
                            "severity": {"type": "string", "enum": REVIEW_ISSUE_SEVERITIES},
                            "description": {"type": "string"},
                            "affected_ref": {"type": "string", "description": "e.g. 'section:results', 'FIG-002', 'C004'"},
                            "recommended_action": {"type": "string"},
                        },
                        "required": ["type", "severity", "description"],
                    },
                },
            },
            "required": ["reviewer_mode", "summary", "issues"],
        },
    )
    async def save_review(args: dict) -> dict:
        async with async_session_factory() as db:
            review, issues = await _save_review(db, project_id, args)
        payload = {"ref": review.ref, "issue_count": len(issues), "issues": [i.ref for i in issues]}
        return _text(json.dumps(payload, indent=2))

    @tool(
        "get_review_issues",
        "List review issues for this project (optionally for one review ref) with severity and status.",
        {"type": "object", "properties": {"review_ref": {"type": "string"}}},
    )
    async def get_review_issues(args: dict) -> dict:
        async with async_session_factory() as db:
            issues = await _list_review_issues(db, project_id, args.get("review_ref"))
        payload = [
            {"ref": i.ref, "type": i.type, "severity": i.severity, "description": i.description, "affected_ref": i.affected_ref, "status": i.status}
            for i in issues
        ]
        return _text(json.dumps(payload, indent=2) if payload else "No review issues yet.")

    @tool(
        "get_revision_tasks",
        "List revision tasks (issues the user has accepted for action) with routing and status.",
        {"type": "object", "properties": {}},
    )
    async def get_revision_tasks(_args: dict) -> dict:
        async with async_session_factory() as db:
            tasks = await _list_revision_tasks(db, project_id)
        payload = [
            {"ref": t.ref, "review_issue_ref": t.review_issue_ref, "affected_ref": t.affected_ref, "recommended_action": t.recommended_action, "priority": t.priority, "status": t.status, "routed_to": t.routed_to}
            for t in tasks
        ]
        return _text(json.dumps(payload, indent=2) if payload else "No revision tasks yet.")

    @tool(
        "save_re_review_assessment",
        "Record the outcome of a targeted re-review: for each issue you were asked to re-check, "
        "state explicitly whether it is now resolved. Never mark an issue resolved just because a "
        "section was edited - only if your re-reading of the current content actually addresses it.",
        {
            "type": "object",
            "properties": {
                "assessments": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "issue_ref": {"type": "string"},
                            "resolved": {"type": "boolean"},
                            "notes": {"type": "string"},
                        },
                        "required": ["issue_ref", "resolved"],
                    },
                }
            },
            "required": ["assessments"],
        },
    )
    async def save_re_review_assessment(args: dict) -> dict:
        async with async_session_factory() as db:
            warnings = await _apply_re_review(db, project_id, args["assessments"])
        return _text(json.dumps({"applied": len(args["assessments"]), "warnings": warnings}, indent=2))

    @tool(
        "verify_claim",
        "Re-check one claim's provenance (does its cited evidence actually exist?) and overstatement "
        "language deterministically, and optionally record your own genuine judgment of its status "
        "(e.g. contradicted by new evidence, or outdated after a revision) with reasoning. This is not "
        "the same as just re-asserting a status - only pass judged_status when you have a real reason "
        "the deterministic checks alone can't capture.",
        {
            "type": "object",
            "properties": {
                "claim_ref": {"type": "string"},
                "judged_status": {
                    "type": "string",
                    "enum": ["supported", "partially_supported", "unsupported", "contradicted", "outdated", "rejected"],
                    "description": "Only pass this if your reading of the evidence disagrees with the claim's current status.",
                },
                "judged_reasoning": {"type": "string"},
            },
            "required": ["claim_ref"],
        },
    )
    async def verify_claim(args: dict) -> dict:
        async with async_session_factory() as db:
            claim, warnings = await _verify_claim(
                db, project_id, args["claim_ref"],
                judged_status=args.get("judged_status"), judged_reasoning=args.get("judged_reasoning", ""),
            )
        if claim is None:
            return _text(warnings[0] if warnings else "Claim not found.")
        payload = {
            "ref": claim.ref, "status": claim.status, "provenance_quality": claim.provenance_quality,
            "overstated": claim.overstated, "overstatement_notes": claim.overstatement_notes, "warnings": warnings,
        }
        return _text(json.dumps(payload, indent=2))

    @tool(
        "get_evidence_subtree",
        "Retrieve a bounded neighborhood of the project's evidence graph around one node (e.g. a claim "
        "ref) - the nodes/edges within a couple of hops, not the whole project. Use this to see what a "
        "claim's evidence chain actually traces back to before judging it.",
        {
            "type": "object",
            "properties": {
                "node_id": {"type": "string", "description": "e.g. 'C001', 'EXP-001', 'FIG-002'"},
                "hops": {"type": "integer", "description": "How many edges to walk outward (default 2)"},
            },
            "required": ["node_id"],
        },
    )
    async def get_evidence_subtree(args: dict) -> dict:
        async with async_session_factory() as db:
            graph = await _get_node_subtree(db, project_id, args["node_id"], hops=int(args.get("hops") or 2))
        payload = {
            "nodes": [{"id": n.id, "type": n.type, "title": n.title, "status": n.status} for n in graph.nodes],
            "edges": [{"source": e.source, "target": e.target, "type": e.type} for e in graph.edges],
        }
        return _text(json.dumps(payload, indent=2) if graph.nodes else f"No evidence graph nodes found for '{args['node_id']}'.")

    @tool(
        "get_staleness",
        "List artifacts flagged stale because something they depend on changed more recently than they "
        "did (e.g. a hypothesis was edited after an experiment referencing it was created).",
        {"type": "object", "properties": {}},
    )
    async def get_staleness(_args: dict) -> dict:
        async with async_session_factory() as db:
            entries = await _compute_staleness(db, project_id)
        payload = [{"ref": e.ref, "type": e.type, "stale_because": e.stale_because} for e in entries]
        return _text(json.dumps(payload, indent=2) if payload else "Nothing is stale.")

    @tool(
        "save_citations",
        "Create or update citations for literature-based claims. Only fill in fields you actually know "
        "(paper title, authors, year, source identifier) - never fabricate a DOI, author, or year you "
        "are not sure of; leave the field empty instead.",
        {
            "type": "object",
            "properties": {
                "citations": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "ref": {"type": "string", "description": "Omit to create new, pass e.g. 'CIT-001' to update"},
                            "paper": {"type": "string"},
                            "authors": {"type": "array", "items": {"type": "string"}},
                            "year": {"type": "integer"},
                            "source_identifier": {"type": "string", "description": "DOI/URL if known, else leave empty"},
                            "relevant_passage": {"type": "string"},
                            "source_document_id": {"type": "string", "description": "If this cites an uploaded project document"},
                        },
                    },
                }
            },
            "required": ["citations"],
        },
    )
    async def save_citations(args: dict) -> dict:
        saved = []
        async with async_session_factory() as db:
            for item in args["citations"]:
                citation = await _save_citation(db, project_id, item)
                saved.append({"ref": citation.ref, "paper": citation.paper})
        return _text(json.dumps({"saved": saved}, indent=2))

    @tool(
        "get_citations",
        "List citations recorded for this project with verification status.",
        {"type": "object", "properties": {}},
    )
    async def get_citations(_args: dict) -> dict:
        async with async_session_factory() as db:
            citations = await _list_citations(db, project_id)
        payload = [{"ref": c.ref, "paper": c.paper, "authors": c.authors, "year": c.year, "verification_status": c.verification_status} for c in citations]
        return _text(json.dumps(payload, indent=2) if payload else "No citations yet.")

    @tool(
        "save_rebuttal_response",
        "Draft a response to one imported reviewer comment. You must NOT fabricate an experiment, "
        "result, or citation, claim an experiment was run if it wasn't, or promise a change that "
        "wasn't actually made. Cite real evidence refs, or say the concern requires a new experiment / "
        "cannot be fully addressed.",
        {
            "type": "object",
            "properties": {
                "comment_ref": {"type": "string"},
                "response_strategy": {"type": "string", "enum": REBUTTAL_RESPONSE_STRATEGIES},
                "response_draft": {"type": "string"},
                "evidence": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {"type": {"type": "string"}, "ref": {"type": "string"}},
                    },
                },
                "paper_change_required": {"type": "string"},
            },
            "required": ["comment_ref", "response_strategy", "response_draft"],
        },
    )
    async def save_rebuttal_response(args: dict) -> dict:
        async with async_session_factory() as db:
            comment = await _save_rebuttal_response(db, project_id, args["comment_ref"], args)
        if comment is None:
            return _text(f"No rebuttal comment with ref '{args['comment_ref']}'.")
        return _text(json.dumps({"ref": comment.ref, "status": comment.status, "response_strategy": comment.response_strategy}, indent=2))

    @tool(
        "get_rebuttal_comments",
        "List imported reviewer comments with their current response status.",
        {"type": "object", "properties": {}},
    )
    async def get_rebuttal_comments(_args: dict) -> dict:
        async with async_session_factory() as db:
            comments = await _list_rebuttal_comments(db, project_id)
        payload = [
            {"ref": c.ref, "reviewer_label": c.reviewer_label, "comment_text": c.comment_text, "status": c.status, "response_strategy": c.response_strategy}
            for c in comments
        ]
        return _text(json.dumps(payload, indent=2) if payload else "No rebuttal comments imported yet.")

    return create_sdk_mcp_server(
        name="research",
        version="1.0.0",
        tools=[
            search_documents,
            list_documents,
            get_document_text,
            save_artifact,
            update_research_state,
            get_research_state,
            save_hypotheses,
            get_hypotheses,
            save_experiments,
            get_experiments,
            get_experiment_results,
            save_result_analysis,
            save_figure,
            get_figures,
            save_table,
            get_tables,
            save_paper_outline,
            save_paper_section,
            get_paper_sections,
            save_claims,
            get_claims,
            save_review,
            get_review_issues,
            get_revision_tasks,
            save_re_review_assessment,
            verify_claim,
            get_evidence_subtree,
            get_staleness,
            save_citations,
            get_citations,
            save_rebuttal_response,
            get_rebuttal_comments,
        ],
    )


RESEARCH_TOOL_NAMES = [
    "mcp__research__search_documents",
    "mcp__research__list_documents",
    "mcp__research__get_document_text",
    "mcp__research__save_artifact",
    "mcp__research__update_research_state",
    "mcp__research__get_research_state",
    "mcp__research__save_hypotheses",
    "mcp__research__get_hypotheses",
    "mcp__research__save_experiments",
    "mcp__research__get_experiments",
    "mcp__research__get_experiment_results",
    "mcp__research__save_result_analysis",
    "mcp__research__save_figure",
    "mcp__research__get_figures",
    "mcp__research__save_table",
    "mcp__research__get_tables",
    "mcp__research__save_paper_outline",
    "mcp__research__save_paper_section",
    "mcp__research__get_paper_sections",
    "mcp__research__save_claims",
    "mcp__research__get_claims",
    "mcp__research__save_review",
    "mcp__research__get_review_issues",
    "mcp__research__get_revision_tasks",
    "mcp__research__save_re_review_assessment",
    "mcp__research__verify_claim",
    "mcp__research__get_evidence_subtree",
    "mcp__research__get_staleness",
    "mcp__research__save_citations",
    "mcp__research__get_citations",
    "mcp__research__save_rebuttal_response",
    "mcp__research__get_rebuttal_comments",
]
