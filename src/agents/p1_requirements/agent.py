"""Phase P1 - Requirements Agent.

Responsibilities (Person 1 / "left wing"):
* analyse a vague initial description and ask clarifying questions instead of
  guessing (requirements imprecision),
* fold the developer's answers into a final document,
* refine the document on developer feedback without losing ids.

The agent is deliberately stateless: the :class:`RequirementsDocument` is the
only state, which keeps it easy to test and to persist between sessions.
"""

from __future__ import annotations

from typing import Dict, List

from src.agents.p1_requirements.prompts import (
    P1_ELICITATION_SYSTEM_PROMPT,
    P1_ELICITATION_WITH_ANSWERS_PROMPT,
    P1_REFINEMENT_SYSTEM_PROMPT,
)
from src.core.llm import LLMClient
from src.core.state import RequirementsDocument


class RequirementsAgent:
    """Turns a vague description into a reviewable requirements document."""

    def __init__(self, llm_client: LLMClient | None = None) -> None:
        self.llm = llm_client or LLMClient()

    # -- step 1: elicitation ----------------------------------------------
    def analyze_initial_prompt(self, raw_prompt: str) -> RequirementsDocument:
        """Analyse the initial description and (if needed) ask questions."""
        if not raw_prompt or not raw_prompt.strip():
            raise ValueError("The initial description must not be empty.")

        user_msg = (
            f"Initial developer description:\n\"\"\"\n{raw_prompt.strip()}\n\"\"\"\n\n"
            "Analyse this description. If important details about scope, error "
            "handling, persistence, user roles, AI/external boundaries or "
            "non-functional requirements are ambiguous or missing, set "
            "is_ambiguous = true and formulate 3 to 5 clarifying questions. "
            "Also provide a preliminary draft of user, system and non-functional "
            "requirements based on what is already stated."
        )
        doc = self.llm.call_structured(
            system_prompt=P1_ELICITATION_SYSTEM_PROMPT,
            user_prompt=user_msg,
            response_model=RequirementsDocument,
        )
        return self._normalise(doc, raw_prompt)

    # -- step 2: incorporate answers --------------------------------------
    def incorporate_answers(
        self, doc: RequirementsDocument, answers: Dict[str, str]
    ) -> RequirementsDocument:
        """Apply the developer's answers and produce the final document."""
        if doc is None:
            raise ValueError("A requirements document is required.")

        applied = 0
        for question in doc.clarification_questions:
            answer = answers.get(question.id)
            if answer is not None and str(answer).strip():
                question.answer = str(answer).strip()
                applied += 1

        if not applied:
            # Nothing to incorporate: keep the document untouched rather than
            # paying for an LLM round-trip that cannot add information.
            return doc

        qa_block = "\n".join(
            f"- [{q.id} | {q.category}] Q: {q.question}\n  A: {q.answer}"
            for q in doc.clarification_questions
            if q.answer
        )
        user_msg = (
            f"Initial description:\n{doc.raw_prompt}\n\n"
            f"Developer's answers to the clarifying questions:\n{qa_block}\n\n"
            "Now produce the complete, unambiguous RequirementsDocument. Set "
            "is_ambiguous = false, fill clarification_questions with the answers, "
            "and make sure every system requirement has testable acceptance "
            "criteria and that NFRs are measurable."
        )

        result = self.llm.call_structured(
            system_prompt=P1_ELICITATION_WITH_ANSWERS_PROMPT,
            user_prompt=user_msg,
            response_model=RequirementsDocument,
        )

        # Guarantee traceability: never lose a question or an answer.
        result.raw_prompt = doc.raw_prompt
        result.clarification_questions = doc.clarification_questions
        result.is_approved = False
        return self._normalise(result, doc.raw_prompt, reset_ambiguity=True)

    # -- step 3: refinement loop ------------------------------------------
    def refine_requirements(
        self, doc: RequirementsDocument, developer_feedback: str
    ) -> RequirementsDocument:
        """Apply developer feedback to an already reviewed document."""
        if not developer_feedback or not developer_feedback.strip():
            raise ValueError("Developer feedback must not be empty.")

        user_msg = (
            f"Current Requirements Document (JSON):\n{doc.model_dump_json(indent=2)}\n\n"
            f"Developer feedback / change request:\n\"\"\"\n"
            f"{developer_feedback.strip()}\n\"\"\"\n\n"
            "Update the RequirementsDocument accordingly."
        )
        result = self.llm.call_structured(
            system_prompt=P1_REFINEMENT_SYSTEM_PROMPT,
            user_prompt=user_msg,
            response_model=RequirementsDocument,
        )
        result.raw_prompt = doc.raw_prompt
        if not result.clarification_questions:
            result.clarification_questions = doc.clarification_questions
        result.is_approved = False
        return self._normalise(result, doc.raw_prompt)

    # -- internal helpers --------------------------------------------------
    @staticmethod
    def _normalise(
        doc: RequirementsDocument,
        raw_prompt: str,
        reset_ambiguity: bool = False,
    ) -> RequirementsDocument:
        """Repair small, predictable model slips so downstream code can rely
        on the document's invariants."""
        doc.raw_prompt = raw_prompt

        # Guarantee unique, non-empty question ids.
        seen: set[str] = set()
        for index, question in enumerate(doc.clarification_questions, start=1):
            if not question.id or question.id in seen:
                question.id = f"Q{index}"
            seen.add(question.id)

        # Guarantee unique system-requirement ids and a UR reference.
        for index, req in enumerate(doc.system_requirements, start=1):
            if not req.id:
                req.id = f"REQ-{index}"
            if not req.user_requirement_ref:
                req.user_requirement_ref = "UR-1" if doc.user_requirements else ""
            if not req.acceptance_criteria:
                req.acceptance_criteria = [
                    "The behaviour described in the specification can be "
                    "observed and checked."
                ]

        # Guarantee unique NFR ids.
        for index, nfr in enumerate(doc.non_functional_requirements, start=1):
            if not nfr.id:
                nfr.id = f"NFR-{index}"

        if reset_ambiguity:
            # Recompute from the questions that are *still* open. This must not
            # be guarded by `doc.is_ambiguous`: the prompt for the
            # with-answers call tells the model to set is_ambiguous = false
            # unconditionally, so by the time we get here the flag is already
            # False and a partially answered questionnaire would be approved
            # with its gaps silently open.
            doc.is_ambiguous = bool(doc.unanswered_questions())

        return doc

    # -- reporting helpers -------------------------------------------------
    @staticmethod
    def format_questions(doc: RequirementsDocument) -> List[str]:
        """Render open questions for the CLI/UI."""
        return [
            f"[{q.id} | {q.category}] {q.question}"
            for q in doc.unanswered_questions()
        ]