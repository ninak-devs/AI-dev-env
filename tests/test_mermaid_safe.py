"""The diagram text handed to the bundled Mermaid 10.2.4 is made safe for it."""

from src.ui.components.diagram import mermaid_safe


def test_semicolons_in_sequence_messages_become_entities():
    body = 'sequenceDiagram\n  A-->>B: Warning: title1; title2; ...\n  %% keep; this'
    out = mermaid_safe(body)
    assert "title1#59; title2#59; ..." in out
    assert "%% keep; this" in out


def test_sequence_after_leading_comment_is_detected():
    out = mermaid_safe("%% entities: Task\nsequenceDiagram\n  A->>B: a; b")
    assert "a#59; b" in out


def test_flowchart_stereotypes_become_guillemets():
    out = mermaid_safe('flowchart LR\n  A -.->|"<<include>>"| B\n  C["<<component>>\\nX"]')
    assert '|"«include»"|' in out
    assert '"«component»\\nX"' in out


def test_class_diagram_annotations_and_other_semicolons_are_untouched():
    body = "classDiagram\n  class S {\n    <<enumeration>>\n    open\n  }"
    assert mermaid_safe(body) == body
    flow = 'flowchart TD\n  A["x; y"]'
    assert mermaid_safe(flow) == flow
