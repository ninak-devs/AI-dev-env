"""Command line driver for Person 1's scope: P1 -> review -> P2 -> P3 -> export.

Each phase ends at a review gate. The developer can approve, request a
change, or abort. Nothing advances without an explicit approval, which is the
human-in-the-loop requirement of the project.

Usage::

    python -m src.cli_left_wing --project showcases/01_small_task_tracker

Options:
    --prompt      initial description (skips the interactive first question)
    --no-cache    bypass the on-disk LLM response cache
    --auto        non-interactive demo: answers questions with --answer-text
                  and approves every phase (useful for smoke tests)
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from src.agents.p1_requirements.agent import RequirementsAgent
from src.agents.p2_p3_design.agent import DesignAgent
from src.agents.p2_p3_design.exporter import export_left_wing_artefacts
from src.core.llm import LLMClient, LLMError
from src.core.state import RequirementsDocument, UMLDiagrams


def _print_requirements(doc: RequirementsDocument) -> None:
    print("\n--- Requirements ---")
    print(f"ambiguous: {doc.is_ambiguous}")
    for ur in doc.user_requirements:
        print(f"  {ur}")
    for sr in doc.system_requirements:
        print(f"  {sr.id} ({sr.user_requirement_ref}) {sr.title}")
        for ac in sr.acceptance_criteria:
            print(f"      - {ac}")
    for nfr in doc.non_functional_requirements:
        print(f"  {nfr.id} [{nfr.category}] {nfr.constraint}")


def _print_design(design: UMLDiagrams) -> None:
    print("\n--- Design ---")
    for name, label in UMLDiagrams.DIAGRAM_FIELDS.items():
        body = getattr(design, name)
        status = "ok" if (body or "").strip() else "MISSING"
        print(f"  {label:<24} {status}")
    print(f"  decisions: {[ad.id for ad in design.architectural_decisions]}")
    audit = design.consistency_check
    if audit:
        print(f"  consistent: {audit.is_consistent}")
        for issue in audit.issues_found:
            print(f"      ! {issue}")


def _ask_questions(doc: RequirementsDocument, answer_text: str | None, auto: bool):
    """Collect answers for the open clarification questions."""
    open_questions = doc.unanswered_questions()
    if not open_questions:
        return doc

    print("\nThe agent needs clarification:")

    answers: dict[str, str] = {}
    for q in open_questions:
        if auto and answer_text:
            answers[q.id] = answer_text
        else:
            # Re-print the question immediately before its own prompt. Printing
            # the whole list up-front loses the question text to terminal echo
            # when the developer types, leaving them answering a blank prompt.
            print(f"\n  [{q.id} | {q.category}]")
            print(f"  {q.question}")
            try:
                answers[q.id] = input(f"  {q.id}> ").strip()
            except EOFError:
                answers[q.id] = ""
    return answers


def run(project_dir: Path, prompt: str, auto: bool, answer_text: str | None, use_cache: bool) -> int:
    llm = LLMClient(use_cache=use_cache)
    req_agent = RequirementsAgent(llm)
    design_agent = DesignAgent(llm)

    # ---- P1: elicitation -------------------------------------------------
    print(f"\n[P1] Analysing the initial description for project '{project_dir.name}'")
    doc = req_agent.analyze_initial_prompt(prompt)
    _print_requirements(doc)

    if doc.is_ambiguous and doc.unanswered_questions():
        answers = _ask_questions(doc, answer_text, auto)
        print("\n[P1] Folding the answers into the requirements document...")
        doc = req_agent.incorporate_answers(doc, answers)
        _print_requirements(doc)

    if not auto:
        feedback = input("\n[Review] Feedback or change request (empty = approve): ").strip()
        if feedback:
            doc = req_agent.refine_requirements(doc, feedback)
            _print_requirements(doc)

    # A gate that approves a document with open questions is not a gate. The
    # agent recomputes is_ambiguous from the still-unanswered questions, so
    # surface them here and require an explicit override instead of silently
    # exporting a requirements document with known holes.
    open_questions = doc.unanswered_questions()
    if open_questions:
        print("\n[Review] WARNING: unresolved clarification questions:")
        for q in open_questions:
            print(f"  [{q.id} | {q.category}] {q.question}")
        print("  These gaps are NOT resolved; the design derived from this")
        print("  document may contradict them.")
        if not auto:
            confirm = input("  Type 'approve' to approve anyway: ").strip().lower()
            if confirm != "approve":
                print("  Not approved - stopping before design generation.")
                return 1
    doc.is_approved = True

    # ---- P2: design ------------------------------------------------------
    print("\n[P2] Generating the UML design from the approved requirements...")
    design = design_agent.generate_initial_design(doc)
    _print_design(design)

    # ---- P3: refinement loop --------------------------------------------
    iterations = 0
    while not auto:
        feedback = input(
            "\n[P3] Design change request (empty = approve, 'review' = self-audit): "
        ).strip()
        if not feedback:
            break
        if feedback.lower() == "review":
            audit = design_agent.self_review_design(design, doc)
            print(f"  consistent: {audit.is_consistent}")
            for issue in audit.issues_found:
                print(f"    ! {issue}")
            for suggestion in audit.improvement_suggestions:
                print(f"    > {suggestion}")
            continue
        design = design_agent.refine_design(design, doc, feedback)
        _print_design(design)
        iterations += 1
    design.is_approved = True

    # ---- export ----------------------------------------------------------
    export_left_wing_artefacts(project_dir, doc, design)
    print(f"\nArtefacts written to {project_dir}/")
    print(f"  - p1_requirements/requirements.json|.md")
    print(f"  - p2_design/*.mmd + design.json")
    print(f"  - docs/design.md (open the Markdown preview to see the diagrams)")
    print(f"P3 refinements applied: {iterations}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Person 1 pipeline (P1-P3)")
    parser.add_argument("--project", default="showcases/01_small_task_tracker",
                        help="output folder for the generated artefacts")
    parser.add_argument("--prompt", default=None, help="initial software description")
    parser.add_argument("--auto", action="store_true", help="non-interactive demo mode")
    parser.add_argument("--answer-text", default=None,
                        help="answer used for every clarification question in --auto mode")
    parser.add_argument("--no-cache", action="store_true", help="bypass the LLM cache")
    args = parser.parse_args(argv)

    prompt = args.prompt
    if prompt is None:
        if args.auto:
            prompt = "A small to-do app to manage and search tasks."
        else:
            prompt = input("Describe the software you want to build: ").strip()

    try:
        return run(
            Path(args.project),
            prompt,
            auto=args.auto,
            answer_text=args.answer_text,
            use_cache=not args.no_cache,
        )
    except LLMError as exc:
        print(f"\n[LLM error] {exc}", file=sys.stderr)
        print(
            "Hint: set OPENROUTER_API_KEY in .env (see .env.example) and check "
            "your network/rate limit.",
            file=sys.stderr,
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())