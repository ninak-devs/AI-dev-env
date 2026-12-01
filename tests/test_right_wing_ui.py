"""Exercise the Streamlit review gates without Docker or an LLM."""

from streamlit.testing.v1 import AppTest

from src.core.state import DeploymentArtefacts, GeneratedCode, TestResult as P5Result
from src.ui import app


def test_right_wing_requires_separate_execution_approvals(monkeypatch):
    actions = []
    monkeypatch.setattr(app, "get_llm", lambda: object())

    def generate_code(self, req, design):
        assert design.is_approved
        return GeneratedCode(files={"app.py": "pass"}, validation_ok=True)

    def run_tests(self, req, code, *, design=None, allow_execution=False, reviewed_tests=None):
        files = {"tests/test_app.py": "def test_example(): assert True"}
        if allow_execution:
            assert reviewed_tests == files and code.is_approved
            actions.append("P5 execution")
        return P5Result(test_files=files, passed=allow_execution,
                        execution_skipped=not allow_execution)

    def generate_deployment(self, req, code, *, design):
        assert not self.allow_execution
        return DeploymentArtefacts(validation_ok=True)

    def build(self, code, deployment):
        assert self.allow_execution
        actions.append("P6 execution")
        deployment.build_status = "failed"
        deployment.build_log = "Fixture verification result."

    monkeypatch.setattr(app.CodeGenerationAgent, "generate_code", generate_code)
    monkeypatch.setattr(app.TestingAgent, "generate_and_test", run_tests)
    monkeypatch.setattr(app.DeploymentAgent, "generate_deployment", generate_deployment)
    monkeypatch.setattr(app.DeploymentAgent, "build_and_verify", build)
    page = AppTest.from_string("""
import streamlit as st
from src.core.state import RequirementsDocument, UMLDiagrams
from src.ui.app import _init_state, _p4_p6_tab
_init_state()
if st.session_state.req_doc is None:
    st.session_state.req_doc = RequirementsDocument(is_approved=True)
    st.session_state.design = UMLDiagrams(class_diagram="classDiagram\\nclass Demo")
_p4_p6_tab()
""").run()

    def button(label):
        return next(item for item in page.button if item.label == label)

    assert [item.label for item in page.button] == ["Approve design for code generation"]
    button("Approve design for code generation").click().run()
    button("Generate code").click().run()
    button("Approve generated code").click().run()
    button("Generate tests").click().run()
    button("Generate deployment artefacts").click().run()
    assert not actions
    assert button("Approve and verify deployment in Docker").disabled
    button("Approve and run tests in Docker").click().run()
    assert actions == ["P5 execution"]
    assert not page.exception
    # A new test execution clears the old deployment and requires a new approval.
    button("Generate deployment artefacts").click().run()
    button("Approve and verify deployment in Docker").click().run()
    assert actions == ["P5 execution", "P6 execution"]
    assert any(item.value == "Fixture verification result." for item in page.code)

    # Reloading the same unapproved design must discard cached approval.
    page.session_state.design = page.session_state.design.model_copy(
        update={"is_approved": False},
    )
    page.run()
    assert [item.label for item in page.button] == ["Approve design for code generation"]
    assert page.session_state.deployment is None
    button("Approve design for code generation").click().run()
    button("Generate code").click().run()

    page.session_state.design.class_diagram += "\nclass Changed"
    page.run()
    assert [item.label for item in page.button] == ["Approve design for code generation"]
    assert page.session_state.deployment is None
