"""Source prompt templates for the W16/W17 trace explorer. No model calls or case data."""


def library() -> dict[str, list[list[str]]]:
    """Group templates by logged stage. Some stages have several conditional prompt parts."""
    from medharness import (
        adaptive,
        claims,
        condition_graph,
        dependency_audit,
        expansion,
        focus,
        grounding,
        prompts,
        question_graph,
        reconsider,
        report_reader,
        result_memory,
        scope_synthesis,
        study_binding,
        study_graph,
    )
    from scripts.w7_eval import SUPPORT

    def writer(prompt, detail="System"):
        return ["Qwen3.5-35B-A3B · " + detail, prompt]

    def verifier(prompt, detail="System"):
        return ["gpt-oss-20b · " + detail, prompt]

    # The shared guides are part of the user message. Only these routes ran a focus writer.
    guides = [
        [f"User guide · {kind} only", focus.GUIDES[kind]]
        for kind in ("comparison", "mechanism", "clinical")
    ]
    # These fragments are inline in focus.compose and claims._locate.
    clinical = """
Use up to {cfg['max_sentences']} concise sentences about the requested outcomes only.
Name the exposure or treatment in each result. When a timing effect applies to a treatment
class, use that class as the subject. Name a specific regimen, trial or subgroup only when
explicitly linked to that result. Do not borrow names, thresholds or risk factors from other
outcomes. Preserve each supported contrast, timing condition and uncertainty. Keep recommendations
separate. Cite the context defining every abbreviation and population, as well as the result."""
    length = (
        "\nGive up to {cfg['max_sentences']} concise, "
        "self-contained answer sentences of about 20 words each."
    )
    mechanism = """
Start with the overall relationship most directly answering the question.
Avoid bare changes with an implicit setting. For instance, use 'In patients with condition X,
variants of gene Y were associated with both treatment failure on drug Z and subsequent progression'
instead of a variant list if those relationships are supported. Distinguish the results for each
molecular actor, including specific functional experiments that test a proposed interaction."""
    repair = """
A separate check has found an unsupported detail. Return a narrower sentence based on
the result itself, even if the original sounds plausible. Never transfer details from a
different outcome. Omit unsupported specificity, keeping the original subject and endpoint."""
    graph_instruction = writer(
        question_graph._WRITE, "System addition · W17 R and B only"
    )
    return {
        "plan": [writer(prompts.PLAN_SYSTEM), ["User template", prompts.PLAN_USER]],
        "question_links": [
            writer(question_graph._LINK, "System · initial evidence window")
        ],
        "compose": [
            writer(
                prompts.COMPOSE_SYSTEM
                + prompts.PRECISE
                + prompts.FOCUSED
                + prompts.INTERVALS,
                "System · draft and rewrites",
            ),
            graph_instruction,
            ["User template · draft and rewrites", prompts.COMPOSE_USER],
            [
                "User addition · optional result index after expansion",
                result_memory._VIEW_GUIDE,
            ],
            writer(
                adaptive.MERGE,
                "Separate selection call · only when changes and usage are logged",
            ),
        ],
        "expand": [writer(expansion.SYSTEM), ["User template", expansion.USER]],
        "route": [writer(focus._ROUTE, "System · skipped for rule-based routing")],
        "focus_papers": [writer(focus._PICK), *guides],
        "focus_core": [writer(focus._CORE), *guides],
        "result_memory": [
            writer(result_memory._READ),
            [
                "System addition · retry after truncation",
                " Return at most three distinct findings.",
            ],
        ],
        "focus_write": [
            writer(focus._WRITE),
            *guides,
            [
                "User instructions · comparison only",
                focus._EXTRA["comparison"] + length,
            ],
            [
                "User instructions · mechanism only",
                focus._EXTRA["mechanism"] + length + mechanism,
            ],
            ["User instructions · clinical only", clinical],
            ["User addition · study map", study_graph._GUIDE],
        ],
        "locate_result": [
            writer(claims._SCOPE),
            ["System addition · repair only", repair],
        ],
        "check_sentence": [
            verifier(grounding._SYSTEM, "System · sentence and cited excerpts")
        ],
        "check_revision": [verifier(claims._REVISION)],
        "report_links": [writer(question_graph._LINK, "System · one report")],
        "report_read": [writer(report_reader._READ), graph_instruction],
        "report_check": [
            verifier(report_reader._CHECK, "System · after rule checks pass")
        ],
        "report_merge": [writer(report_reader._SCOPE_MERGE)],
        "study_map": [writer(study_binding._MAP)],
        "study_pick": [writer(study_binding._PICK)],
        "study_check": [
            verifier(study_binding._VERIFY, "System · after rule checks pass")
        ],
        "study_merge": [writer(report_reader._SCOPE_MERGE)],
        "study_repair": [writer(study_binding._FIX)],
        "scope_review": [writer(scope_synthesis._SCOPE)],
        "scope_pick": [writer(scope_synthesis._SELECT)],
        "scope_revision": [writer(scope_synthesis._PRUNE)],
        "scope_appeal": [
            verifier(scope_synthesis._REVIEW, "System · proposed removals only")
        ],
        "contrast": [writer(scope_synthesis._RELATE)],
        "contrast_check": [verifier(scope_synthesis._AUDIT)],
        "reconsider_pick": [
            writer(reconsider._PICK, "System · more than two recheck candidates")
        ],
        "recheck_source": [verifier(study_binding._VERIFY)],
        "recheck_scope": [writer(reconsider._SCOPE)],
        "recheck_novel": [verifier(reconsider._NOVEL)],
        "recheck_limits": [
            verifier(reconsider._CHECK_LIMITS, "System · proposed additions only")
        ],
        "binding_coverage": [writer(condition_graph._PLAN, "System · arm D only")],
        "binding_write": [writer(condition_graph._ENRICH)],
        "binding_check": [verifier(condition_graph._VERIFY)],
        "dependency_split": [verifier(dependency_audit._SPLIT)],
        "dependency_local": [verifier(dependency_audit._LOCAL)],
        "dependency_joint": [verifier(dependency_audit._JOINT)],
        "support": [
            ["Qwen3-30B-A3B-Instruct-2507 · independent support review", SUPPORT]
        ],
    }
