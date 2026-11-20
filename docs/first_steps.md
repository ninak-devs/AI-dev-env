# First steps: implementing the left wing (P1-P3)

> Historical transcript of the working session that bootstrapped Person 1's scope.
> It records the initial proposal, not the current implementation. Where the
> code below differs from `src/`, the source tree is authoritative.

*User prompt: okay, now help me with all the tasks for Person 1*

Response: The complete implementation for your scope (**Person 1: left wing -
P1, P2 and P3**) covers the OpenRouter base client, the extended data model, and
the requirements and UML design agents including the lecture rules from
*VeloCity*, *Lakeside* and *Piz Alva*.

### Step 1: The foundation (src/core/llm.py & src/core/state.py)

Before your agents can run we need the OpenRouter wrapper (with local JSON
caching, so your daily DeepSeek budget is spared during testing) and the updated
state model with all seven diagram types from the lecture.

#### 1. Create src/core/llm.py

Create this file for communication with deepseek/deepseek-v4.1-flash-1017:

```python
import os
import json
import hashlib
from pathlib import Path
from typing import Type, TypeVar
from pydantic import BaseModel
from openai import OpenAI
from dotenv import load_dotenv

load_dotenv()

T = TypeVar("T", bound=BaseModel)

CACHE_DIR = Path(".llm_cache")
CACHE_DIR.mkdir(exist_ok=True)

class LLMClient:
    def __init__(self):
        api_key = os.getenv("OPENROUTER_API_KEY")
        base_url = os.getenv("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1")
        self.model = os.getenv("OPENROUTER_MODEL", "deepseek/deepseek-v4.1-flash-1017")

        if not api_key or api_key == "your_key_here":
            raise ValueError("OPENROUTER_API_KEY is missing from the .env file!")

        self.client = OpenAI(base_url=base_url, api_key=api_key)

    def _get_cache_path(self, system_prompt: str, user_prompt: str, schema_name: str) -> Path:
        raw = f"{self.model}:{schema_name}:{system_prompt}:{user_prompt}"
        digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()
        return CACHE_DIR / f"{digest}.json"

    def call_structured(
        self,
        system_prompt: str,
        user_prompt: str,
        response_model: Type[T],
        use_cache: bool = True,
    ) -> T:
        """Calls DeepSeek via OpenRouter and enforces a valid Pydantic schema."""
        cache_path = self._get_cache_path(system_prompt, user_prompt, response_model.__name__)
        if use_cache and cache_path.exists():
            data = json.loads(cache_path.read_text(encoding="utf-8"))
            return response_model.model_validate(data)

        schema_json = json.dumps(response_model.model_json_schema(), indent=2)
        full_system = (
            f"{system_prompt}\n\n"
            f"CRITICAL INSTRUCTION: You MUST respond ONLY with a valid JSON object "
            f"that strictly conforms to the following JSON Schema. Do not wrap in markdown blocks "
            f"if possible, and do not add prose before or after the JSON.\n"
            f"JSON Schema:\n{schema_json}"
        )

        response = self.client.chat.completions.create(
            model=self.model,
            messages=[
                {"role": "system", "content": full_system},
                {"role": "user", "content": user_prompt},
            ],
            temperature=0.2,
            response_format={"type": "json_object"},
        )

        content = response.choices[0].message.content.strip()
        # Strip any markdown code fences (```json ... ```)
        if content.startswith("```"):
            content = content.split("\n", 1)[-1]
            if content.endswith("```"):
                content = content.rsplit("```", 1)[0].strip()

        parsed_dict = json.loads(content)
        validated_obj = response_model.model_validate(parsed_dict)

        if use_cache:
            cache_path.write_text(
                json.dumps(validated_obj.model_dump(), indent=2, ensure_ascii=False),
                encoding="utf-8",
            )

        return validated_obj
```

#### 2. Update src/core/state.py

Update src/core/state.py so that all lecture requirements are included (user vs.
system requirements, NFRs, all seven UML diagrams, architectural decisions
AD-1 to AD-n and the consistency audit):

```python
from typing import List, Dict, Optional
from pydantic import BaseModel, Field

# --- P1: Requirements schemas (Person 1) ---
class ClarificationQuestion(BaseModel):
    id: str = Field(description="e.g. Q1")
    category: str = Field(description="Scope, Ambiguity, NFR, Data Privacy or AI Boundary")
    question: str = Field(description="Precise clarifying question for the developer")
    answer: Optional[str] = None

class SystemRequirement(BaseModel):
    id: str = Field(description="Hierarchical ID, e.g. REQ-1.1")
    user_requirement_ref: str = Field(description="Reference to a user requirement, e.g. UR-1")
    title: str
    specification: str = Field(description="Precise, testable system specification")
    acceptance_criteria: List[str]

class NonFunctionalRequirement(BaseModel):
    id: str = Field(description="e.g. NFR-1")
    category: str = Field(description="Performance, Security, Privacy/GDPR, Availability, Usability")
    constraint: str = Field(description="Measurable condition, e.g. response time < 300ms or offline for 48h")

class RequirementsDocument(BaseModel):
    raw_prompt: str
    is_ambiguous: bool = Field(description="True when important information is missing and follow-up questions are needed")
    clarification_questions: List[ClarificationQuestion] = []
    user_requirements: List[str] = Field(default_factory=list, description="UR-1, UR-2: business goals")
    system_requirements: List[SystemRequirement] = []
    non_functional_requirements: List[NonFunctionalRequirement] = []
    is_approved: bool = False

# --- P2 & P3: Design schemas (Person 1) ---
class ArchitecturalDecision(BaseModel):
    id: str = Field(description="e.g. AD-1")
    title: str
    decision: str
    rationale: str = Field(description="Justification including a boundary, privacy or latency argument")

class ConsistencyCheckResult(BaseModel):
    is_consistent: bool
    checks_performed: List[str] = Field(description="Rules checked (Rule 1 to Rule 5)")
    issues_found: List[str] = Field(default_factory=list, description="Contradictions found between diagrams")
    improvement_suggestions: List[str] = Field(default_factory=list, description="Agent suggestions")

class UMLDiagrams(BaseModel):
    use_case_diagram: Optional[str] = Field(None, description="Mermaid flowchart/usecase with a system boundary")
    activity_diagram: Optional[str] = Field(None, description="Mermaid flowchart with swimlanes, confidence guard & unhappy paths")
    class_diagram: Optional[str] = Field(None, description="Mermaid classDiagram (conceptual, singular, incl. AI audit concept)")
    state_machine_diagram: Optional[str] = Field(None, description="Mermaid stateDiagram-v2 matching the status enum")
    sequence_diagram: Optional[str] = Field(None, description="Mermaid sequenceDiagram with solid/dashed arrows & alt/loop")
    component_diagram: Optional[str] = Field(None, description="Mermaid flowchart with <<component>>, interfaces & <<use>>")
    deployment_diagram: Optional[str] = Field(None, description="Mermaid flowchart with <<device>>, <<artifact>> & data path labels")

    architectural_decisions: List[ArchitecturalDecision] = []
    consistency_check: Optional[ConsistencyCheckResult] = None
    is_approved: bool = False

# --- P4, P5, P6, P7 schemas (Person 2 & 3) ---
class GeneratedCode(BaseModel):
    files: Dict[str, str] = Field(default_factory=dict)
    is_approved: bool = False

class TestResult(BaseModel):
    test_files: Dict[str, str] = Field(default_factory=dict)
    passed: bool = False
    coverage_percent: float = 0.0
    stdout: str = ""
    stderr: str = ""
    retry_count: int = 0

class DeploymentArtefacts(BaseModel):
    dockerfile: Optional[str] = None
    docker_compose: Optional[str] = None
    run_script: Optional[str] = None

class ProjectState(BaseModel):
    project_name: str
    current_phase: str = "P1_REQUIREMENTS"
    human_feedback: Optional[str] = None
    requirements: RequirementsDocument
    design: Optional[UMLDiagrams] = None
    code: GeneratedCode = Field(default_factory=GeneratedCode)
    tests: TestResult = Field(default_factory=TestResult)
    deployment: DeploymentArtefacts = Field(default_factory=DeploymentArtefacts)
    drift_detected: bool = False
    ai_log: List[str] = []
```

### Step 2: Phase P1 - requirements agent (src/agents/p1_requirements/)

In the lecture (*Software Engineering Basics*) Prof. Salvaneschi emphasises:

> 1. **Requirements imprecision:** terms like "search" are often ambiguous. The agent must **not guess**, it must ask follow-up questions.
> 2. **User vs. system requirements:** separate the general user intent (1.) from detailed technical system requirements (1.1, 1.2).
> 3. **Non-functional requirements (NFRs):** performance, offline capability, privacy (what may leave the network?).

#### 1. Create src/agents/p1_requirements/prompts.py

```python
P1_ELICITATION_SYSTEM_PROMPT = """You are the Requirements Engineering Agent (Phase P1) in an AI-assisted Software Engineering Environment.
Your job is to turn a developer's initial, possibly vague software description into a precise, structured Requirements Document.

LECTURE RULES YOU MUST ENFORCE:
1. DETECT IMPRECISION & AMBIGUITY:
   - Never guess when critical details are missing!
   - Check for unclear domain scopes (e.g., what does 'search', 'manage', or 'fast' mean?), missing unhappy paths (what happens on invalid input or network failure?), data persistence, and privacy boundaries (especially if external AI/LLM services are involved).
   - If the initial description is vague and NO answers to clarifying questions are provided yet, set `is_ambiguous = True` and generate 3 to 5 sharp `clarification_questions`.

2. USER VS. SYSTEM REQUIREMENTS (Mentcare standard):
   - `user_requirements`: High-level goals from the stakeholder's perspective (e.g., "UR-1: The system shall allow users to...").
   - `system_requirements`: Numbered, precise, testable functional specifications (e.g., "REQ-1.1", "REQ-1.2") with concrete `acceptance_criteria`.

3. NON-FUNCTIONAL REQUIREMENTS (NFRs):
   - Always extract or define measurable NFRs covering Performance (latency), Reliability/Offline behavior, Security, and Data Privacy/Boundaries.
"""

P1_REFINEMENT_SYSTEM_PROMPT = """You are the Requirements Engineering Agent (Phase P1).
The developer has reviewed the Requirements Document and provided feedback or change requests.
Update the Requirements Document consistently across User Requirements, System Requirements, and Non-Functional Requirements.
Set `is_ambiguous = False` unless the developer's request introduces a major contradiction that requires a follow-up question.
"""
```

#### 2. Create src/agents/p1_requirements/agent.py

```python
from typing import List, Dict
from src.core.llm import LLMClient
from src.core.state import RequirementsDocument, ClarificationQuestion
from src.agents.p1_requirements.prompts import (
    P1_ELICITATION_SYSTEM_PROMPT,
    P1_REFINEMENT_SYSTEM_PROMPT,
)

class RequirementsAgent:
    def __init__(self, llm_client: LLMClient | None = None):
        self.llm = llm_client or LLMClient()

    def analyze_initial_prompt(self, raw_prompt: str) -> RequirementsDocument:
        """Step 1: inspects the initial prompt for ambiguity and asks clarifying questions."""
        user_msg = (
            f"Initial developer description:\n\"\"\"\n{raw_prompt}\n\"\"\"\n\n"
            f"Analyze this description. If important details (scope, error handling, persistence, "
            f"AI/external boundaries, or NFRs) are ambiguous or missing, set is_ambiguous=True and "
            f"formulate 3-5 clarifying questions. Also provide a preliminary draft of requirements."
        )
        return self.llm.call_structured(
            system_prompt=P1_ELICITATION_SYSTEM_PROMPT,
            user_prompt=user_msg,
            response_model=RequirementsDocument,
        )

    def incorporate_answers(
        self, doc: RequirementsDocument, answers: Dict[str, str]
    ) -> RequirementsDocument:
        """Step 2: folds the developer's answers in and finalises the document."""
        for q in doc.clarification_questions:
            if q.id in answers:
                q.answer = answers[q.id]

        qa_formatted = "\n".join(
            [f"- [{q.id} ({q.category})] Q: {q.question}\n  A: {q.answer}" for q in doc.clarification_questions]
        )

        user_msg = (
            f"Initial description:\n{doc.raw_prompt}\n\n"
            f"Developer's answers to clarifying questions:\n{qa_formatted}\n\n"
            f"Now produce the complete, unambiguous RequirementsDocument. "
            f"Set is_ambiguous=False and ensure all system_requirements have testable acceptance_criteria."
        )
        result = self.llm.call_structured(
            system_prompt=P1_ELICITATION_SYSTEM_PROMPT,
            user_prompt=user_msg,
            response_model=RequirementsDocument,
        )
        result.clarification_questions = doc.clarification_questions
        result.is_ambiguous = False
        return result

    def refine_requirements(
        self, doc: RequirementsDocument, developer_feedback: str
    ) -> RequirementsDocument:
        """Step 3: interactive revision when the developer requests changes."""
        user_msg = (
            f"Current Requirements Document (JSON):\n{doc.model_dump_json(indent=2)}\n\n"
            f"Developer Feedback / Change Request:\n\"\"\"\n{developer_feedback}\n\"\"\"\n\n"
            f"Update the RequirementsDocument accordingly."
        )
        return self.llm.call_structured(
            system_prompt=P1_REFINEMENT_SYSTEM_PROMPT,
            user_prompt=user_msg,
            response_model=RequirementsDocument,
        )
```

### Step 3: Phases P2 & P3 - UML design & refinement agent (src/agents/p2_p3_design/)

This is where most of the grading points sit (criteria C1, C2, C5 and C7). The
lecture case studies (*VeloCity*, *Lakeside*, *Piz Alva*) prescribe very specific
rules for the diagrams, which we build directly into the system prompts of your
design agent:

> * **Use case diagram:** draw the system boundary explicitly; roles not job titles; goals (verb + object) not UI clicks; an explicit decision whether AI/external services sit inside or outside the boundary.
> * **Activity diagram:** swimlanes (who acts?), a **confidence guard** on AI steps (confidence >= X%) plus a **human review lane**, and modelled **unhappy paths**.
> * **Class diagram:** conceptual (singular nouns, multiplicities 1, 0..1, 1..*). If AI is used: a dedicated audit class (e.g. AIAssessment / TriageResult) with confidence and modelVersion. The status enum must also match the state machine states exactly (**Lakeside Rule 4**).
> * **State machine diagram:** lifecycle of the primary object with clear transition guards.
> * **Sequence diagram:** solid arrows (->>) for requests, dashed (-->>) for responses; business rules as self-messages or alt fragments; ordering as a business argument (e.g. permission/coverage check first, then the AI call).
> * **Component & deployment diagrams:** <<component>> with provided/required interfaces; <<device>> and <<artifact>> with labelled communication paths (protocol + which data crosses the boundary, **Piz Alva & Lakeside rules**).

#### 1. Create src/agents/p2_p3_design/prompts.py

```python
P2_DESIGN_SYSTEM_PROMPT = """You are the Software Architecture & UML Design Agent (Phase P2), trained on Prof. Guido Salvaneschi's software engineering principles.
From the approved Requirements Document, you generate a complete, mutually consistent set of Mermaid.js UML diagrams and Architectural Decisions (AD-1 to AD-n).

STRICT LECTURE RULES FOR EACH DIAGRAM TYPE:

1. USE CASE DIAGRAM (`use_case_diagram` - Mermaid `flowchart LR`):
   - Draw an explicit `subgraph SystemBoundary ["<System Name>"]`.
   - Place actors OUTSIDE the boundary (`Actor(["Role Name"])`). Remember: external systems or external LLM/payment providers are actors too!
   - Name use cases inside the boundary as goals (`Verb + Object`, e.g., `UC1(["Submit Claim"])`), NEVER UI clicks like "Login" or "Click button".
   - Use `-.->|"<<include>>"|` for mandatory sub-goals and `-.->|"<<extend>>"|` for optional ones.
   - Explicitly justify in `architectural_decisions` why any AI/external component is placed INSIDE or OUTSIDE the boundary.

2. ACTIVITY DIAGRAM (`activity_diagram` - Mermaid `flowchart TD`):
   - Use `subgraph` for swimlanes (who performs the actions in it, e.g., User, System/AI, Human Reviewer/Admin).
   - Model ALL unhappy paths (validation errors, out-of-stock, network down, rejected). A diagram with only the happy path is a brochure, not a model!
   - If AI/LLM is part of the project, include the two lecture AI patterns:
     a) A confidence guard decision diamond (e.g., `{"minor AND confidence >= 85%?"}`).
     b) A handover to the human review swimlane when confidence is low.
   - Label EVERY outgoing branch of EVERY decision diamond (`|yes|`, `|no|`).

3. CONCEPTUAL CLASS DIAGRAM (`class_diagram` - Mermaid `classDiagram`):
   - Use singular nouns for class names. Include 2-4 core attributes per class and key methods needed for code generation.
   - Label every association and include multiplicities (`"1" --> "0..*"` or `"1" --> "0..1"`).
   - Include a `<<enumeration>>` class for the main entity's status that matches the state machine states word-for-word (Consistency Rule 4).
   - If the system uses AI decisions, model the AI output as its own class (e.g., `AIAssessment` or `Classification`) with `confidence`, `modelVersion`, and `timestamp` connected with `1..*` to keep audit history.

4. STATE MACHINE DIAGRAM (`state_machine_diagram` - Mermaid `stateDiagram-v2`):
   - Model the lifecycle states of the primary domain entity from `[*]` to final `[*]`.
   - State names MUST be adjectives/statuses (e.g., `Submitted`, `Approved`, `Rejected`, `Closed`), NEVER activities.
   - State names MUST match the status enumeration in the class diagram.

5. SEQUENCE DIAGRAM (`sequence_diagram` - Mermaid `sequenceDiagram`):
   - Time flows downward. Use solid arrows (`->>`) for requests and dashed arrows (`-->>`) for responses.
   - Show business rule checks (e.g., validation, permission check, or confidence check) as self-messages or `alt [condition] ... else ... end` blocks.
   - All non-human participants in the sequence diagram MUST correspond to components/classes in the other diagrams (Consistency Rule 2).

6. COMPONENT DIAGRAM (`component_diagram` - Mermaid `flowchart LR`):
   - Represent building blocks with `["<<component>>\\nComponentName"]`.
   - Show provided interfaces and `-.->|"<<use>>"|` dependencies. Isolate external services or databases behind dedicated adapter/service components.

7. DEPLOYMENT DIAGRAM (`deployment_diagram` - Mermaid `flowchart TB`):
   - Use `subgraph` for physical/virtual nodes (`<<device>>` or `<<executionEnvironment>> Docker`).
   - Place deployable `["<<artifact>>\\nArtifactName"]` inside the nodes.
   - Label EVERY communication path between nodes with BOTH the protocol AND the exact data transmitted (e.g., `-->|"HTTPS: JSON payload (no PII)"|`).
"""

P3_REFINEMENT_SYSTEM_PROMPT = """You are the Design Refinement & Consistency Agent (Phase P3).
Your task is to update the UML design based on developer comments OR perform a strict cross-diagram consistency audit.

Whenever a change is requested to ONE diagram (e.g., adding a class, renaming a state, moving a component, or changing a business rule), you MUST propagate that change across ALL 7 diagrams and the Architectural Decisions (AD-1..n) so they never drift apart:
- Rule 1 (Guard alignment): Business conditions/guards must match across Activity, State Machine, and Sequence diagrams.
- Rule 2 (Participant alignment): Sequence lifelines must exist as classes/components, and components must exist as deployed artifacts on nodes.
- Rule 3 (Boundary & data protection): External calls and data paths must respect the stated NFRs.
- Rule 4 (State-enum alignment): State Machine states must match the class diagram status enumeration word-for-word.
- Rule 5 (Actor alignment): Every use case actor must appear in an activity lane or sequence lifeline.
"""
```

#### 2. Create src/agents/p2_p3_design/agent.py

```python
import re
from typing import List
from src.core.llm import LLMClient
from src.core.state import (
    RequirementsDocument,
    UMLDiagrams,
    ConsistencyCheckResult,
)
from src.agents.p2_p3_design.prompts import (
    P2_DESIGN_SYSTEM_PROMPT,
    P3_REFINEMENT_SYSTEM_PROMPT,
)

class DesignAgent:
    def __init__(self, llm_client: LLMClient | None = None):
        self.llm = llm_client or LLMClient()

    def generate_initial_design(self, req_doc: RequirementsDocument) -> UMLDiagrams:
        """Phase P2: generates all 7 UML diagrams + architectural decisions from the requirements."""
        user_msg = (
            f"Approved Requirements Document:\n{req_doc.model_dump_json(indent=2)}\n\n"
            f"Generate all 7 Mermaid UML diagrams, the Architectural Decisions (AD-1 to AD-5), "
            f"and an initial self-review consistency check."
        )
        design = self.llm.call_structured(
            system_prompt=P2_DESIGN_SYSTEM_PROMPT,
            user_prompt=user_msg,
            response_model=UMLDiagrams,
        )
        # Add the programmatic consistency check
        local_issues = self.run_programmatic_consistency_checks(design)
        if design.consistency_check and local_issues:
            design.consistency_check.issues_found.extend(local_issues)
            design.consistency_check.is_consistent = False
        return design

    def refine_design(self, current_design: UMLDiagrams, req_doc: RequirementsDocument, developer_feedback: str) -> UMLDiagrams:
        """Phase P3: updates the design from developer feedback across all diagrams."""
        user_msg = (
            f"Approved Requirements:\n{req_doc.model_dump_json(indent=2)}\n\n"
            f"Current UML Design:\n{current_design.model_dump_json(indent=2)}\n\n"
            f"Developer Feedback / Question / Change Request:\n\"\"\"\n{developer_feedback}\n\"\"\"\n\n"
            f"Update all affected UML diagrams and Architectural Decisions consistently. "
            f"Verify all 5 consistency rules and document the result in `consistency_check`."
        )
        updated_design = self.llm.call_structured(
            system_prompt=P3_REFINEMENT_SYSTEM_PROMPT,
            user_prompt=user_msg,
            response_model=UMLDiagrams,
        )
        local_issues = self.run_programmatic_consistency_checks(updated_design)
        if updated_design.consistency_check and local_issues:
            updated_design.consistency_check.issues_found.extend(local_issues)
            updated_design.consistency_check.is_consistent = False
        return updated_design

    def self_review_design(self, current_design: UMLDiagrams, req_doc: RequirementsDocument) -> ConsistencyCheckResult:
        """Phase P3: the agent audits its own design for gaps and rule violations."""
        user_msg = (
            f"Requirements:\n{req_doc.model_dump_json(indent=2)}\n\n"
            f"Current UML Design:\n{current_design.model_dump_json(indent=2)}\n\n"
            f"Perform a rigorous self-review of this design against the Requirements and the 5 lecture consistency rules. "
            f"Identify any missing classes, uncovered requirements, unlabelled branches, or mismatches between "
            f"sequence lifelines, classes, components, and deployment artifacts."
        )
        res = self.llm.call_structured(
            system_prompt=P3_REFINEMENT_SYSTEM_PROMPT,
            user_prompt=user_msg,
            response_model=ConsistencyCheckResult,
        )
        local_issues = self.run_programmatic_consistency_checks(current_design)
        if local_issues:
            res.issues_found.extend(local_issues)
            res.is_consistent = False
        return res

    @staticmethod
    def run_programmatic_consistency_checks(design: UMLDiagrams) -> List[str]:
        """Deterministic Python check (IVO - immediately verifiable output, from the lecture)."""
        issues = []

        # 1. Check that all core diagrams exist
        for field_name in [
            "use_case_diagram",
            "activity_diagram",
            "class_diagram",
            "state_machine_diagram",
            "sequence_diagram",
            "component_diagram",
            "deployment_diagram",
        ]:
            val = getattr(design, field_name, None)
            if not val or len(val.strip()) < 15:
                issues.append(f"Diagram '{field_name}' is missing or empty.")

        # 2. Check the Mermaid header syntax
        if design.class_diagram and "classDiagram" not in design.class_diagram:
            issues.append("Class diagram has no valid 'classDiagram' Mermaid header.")
        if design.sequence_diagram and "sequenceDiagram" not in design.sequence_diagram:
            issues.append("Sequence diagram has no valid 'sequenceDiagram' Mermaid header.")
        if design.state_machine_diagram and "stateDiagram" not in design.state_machine_diagram:
            issues.append("State machine diagram has no valid 'stateDiagram-v2' Mermaid header.")

        # 3. Check that architectural decisions (AD-1..n) were documented
        if not design.architectural_decisions:
            issues.append("No architectural decisions (AD-1..n) documented.")

        return issues
```

### Step 4: Export function for docs/design.md (Piz Alva standard)

The *Piz Alva maintenance* exercise in the lecture showed that a good project has
a `docs/design.md` file that bundles the class diagram, the deployment diagram and
the architectural decisions AD-1 to AD-7.

Add this helper to `src/agents/p2_p3_design/exporter.py`; it stores your P1, P2
and P3 results as clean Markdown documentation for your showcase folders:

````python
from pathlib import Path
from src.core.state import RequirementsDocument, UMLDiagrams

def export_left_wing_artefacts(
    output_dir: str | Path,
    req_doc: RequirementsDocument,
    design: UMLDiagrams,
) -> None:
    """Stores Person 1's results as JSON, .mmd and docs/design.md in the showcase folder."""
    base = Path(output_dir)
    req_dir = base / "p1_requirements"
    des_dir = base / "p2_design"
    docs_dir = base / "docs"

    req_dir.mkdir(parents=True, exist_ok=True)
    des_dir.mkdir(parents=True, exist_ok=True)
    docs_dir.mkdir(parents=True, exist_ok=True)

    # 1. Save the requirements
    (req_dir / "requirements.json").write_text(
        req_doc.model_dump_json(indent=2), encoding="utf-8"
    )

    # 2. Save the individual Mermaid files
    diagrams = {
        "01_use_case.mmd": design.use_case_diagram,
        "02_activity.mmd": design.activity_diagram,
        "03_class.mmd": design.class_diagram,
        "04_state_machine.mmd": design.state_machine_diagram,
        "05_sequence.mmd": design.sequence_diagram,
        "06_component.mmd": design.component_diagram,
        "07_deployment.mmd": design.deployment_diagram,
    }
    for filename, content in diagrams.items():
        if content:
            (des_dir / filename).write_text(content, encoding="utf-8")

    # 3. Build the full docs/design.md (as required by case study 4)
    ad_lines = "\n".join(
        [f"| **{ad.id}** | {ad.title} | {ad.decision} | {ad.rationale} |" for ad in design.architectural_decisions]
    )

    md_content = f"""# System Design & Architecture Document

## 1. Requirements Summary
### User Requirements
{chr(10).join([f"- {ur}" for ur in req_doc.user_requirements])}

### System Requirements Specification
{chr(10).join([f"- **{sr.id} ({sr.title}):** {sr.specification}" for sr in req_doc.system_requirements])}

### Non-Functional Requirements
{chr(10).join([f"- **{nfr.id} [{nfr.category}]:** {nfr.constraint}" for nfr in req_doc.non_functional_requirements])}

---

## 2. Architectural Decisions (AD)
| ID | Title | Decision | Rationale |
| :--- | :--- | :--- | :--- |
{ad_lines}

---

## 3. UML Models

### 3.1 Use Case Diagram (System Scope & Boundaries)
```mermaid
{design.use_case_diagram or ""}
```

### 3.2 Activity Diagram (Process, Swimlanes & Unhappy Paths)
```mermaid
{design.activity_diagram or ""}
```

### 3.3 Conceptual Class Diagram (Vocabulary & Multiplicities)
```mermaid
{design.class_diagram or ""}
```

### 3.4 State Machine Diagram (Entity Lifecycle)
```mermaid
{design.state_machine_diagram or ""}
```

### 3.5 Sequence Diagram (Interactions & Guards)
```mermaid
{design.sequence_diagram or ""}
```

### 3.6 Component Diagram (Interfaces & Dependencies)
```mermaid
{design.component_diagram or ""}
```

### 3.7 Deployment Diagram (Nodes, Artifacts & Data Boundaries)
```mermaid
{design.deployment_diagram or ""}
```
"""
    (docs_dir / "design.md").write_text(md_content, encoding="utf-8")
````

---

### Step 5: A test script to try it immediately (`test_person1.py`)

> **Note:** `test_person1.py` was never committed. The script below is kept as a
> record of the original proposal. To drive P1-P3 today, use the Streamlit app
> (`streamlit run src/ui/app.py`) or the CLI (`python -m src.agents... --project`),
> both described in `docs/HANDOVER.md`.

So that you can test and demo your part completely independently of Person 2 and
Person 3, create a file `test_person1.py` in the top-level folder:

```python
from src.agents.p1_requirements.agent import RequirementsAgent
from src.agents.p2_p3_design.agent import DesignAgent
from src.agents.p2_p3_design.exporter import export_left_wing_artefacts

def main():
    req_agent = RequirementsAgent()
    design_agent = DesignAgent()

    # 1. Vague starting prompt (showcase 1: small task tracker)
    vague_prompt = "I need a small to-do app to manage and search tasks."
    print("=== P1: analysing the vague prompt ===")
    doc = req_agent.analyze_initial_prompt(vague_prompt)

    print(f"Ambiguous? {doc.is_ambiguous}")
    for q in doc.clarification_questions:
        print(f"  Question [{q.id} - {q.category}]: {q.question}")

    # 2. Simulate the developer's answers
    sample_answers = {
        q.id: "Storage local in SQLite, CLI interface, search by title and tags, priorities: low/med/high."
        for q in doc.clarification_questions
    }
    print("\n=== P1: processing the developer's answers ===")
    doc = req_agent.incorporate_answers(doc, sample_answers)
    doc.is_approved = True
    print(f"System requirements generated: {len(doc.system_requirements)}")

    # 3. Generate all 7 UML diagrams (P2)
    print("\n=== P2: generating UML diagrams & architectural decisions ===")
    design = design_agent.generate_initial_design(doc)
    print(f"Architectural decisions: {[ad.id for ad in design.architectural_decisions]}")

    # 4. Exercise the design refinement loop (P3)
    print("\n=== P3: exercising the design refinement loop ===")
    feedback = "Add a 'due_date' attribute to the Task class and account for overdue tasks in the state machine and sequence diagram."
    design = design_agent.refine_design(design, doc, feedback)
    design.is_approved = True

    # 5. Export all artefacts to the showcase folder
    export_left_wing_artefacts("showcases/01_small_task_tracker", doc, design)
    print("\nDone! All files were written to 'showcases/01_small_task_tracker/'.")

if __name__ == "__main__":
    main()
```

### How to run your part now

> 1. Do not forget to add an empty `__init__.py` to `src/agents/p1_requirements/` and `src/agents/p2_p3_design/`.
> 2. Run in the terminal:
>    `python test_person1.py`
> 3. Then open the generated file `showcases/01_small_task_tracker/docs/design.md` in VS Code (the Markdown preview renders the Mermaid diagrams graphically).
