"""Draw a Mermaid diagram with the streamlit-mermaid component.

The component bundles Mermaid 10.2.4, which is stricter than current Mermaid
releases. The stored diagrams stay unchanged; only the text handed to the
component is adjusted so that valid diagrams also draw in that version:

- sequence diagrams: ``;`` ends a statement in 10.2.4, so a message such as
  ``Warning: title1; title2`` broke the whole diagram ("Syntax error in
  text"). It is sent as the entity ``#59;``, which Mermaid shows as ``;``.
- flowcharts: stereotype labels such as ``<<include>>`` are read as HTML and
  shown as ``<>``. They are sent as ``«include»``, the UML notation.
"""

from __future__ import annotations

import re

import streamlit as st
from streamlit_mermaid import st_mermaid

_STEREOTYPE = re.compile(r"<<(\w[\w ]*)>>")

# Set by the app to False while it fills a tab that is not open. Drawn in a
# hidden (zero-width) tab, Mermaid 10.2.4 fails with "Syntax error in text";
# the tab is drawn on the rerun that follows opening it.
TAB_OPEN_KEY = "_diagram_tab_open"


def _diagram_type(lines: list[str]) -> str:
    for line in lines:
        text = line.strip()
        if text and not text.startswith("%%"):
            return text.split()[0]
    return ""


def mermaid_safe(body: str) -> str:
    """Return ``body`` adjusted for the Mermaid 10.2.4 bundled in the component."""
    lines = body.strip().splitlines()
    kind = _diagram_type(lines)
    if kind == "sequenceDiagram":
        lines = [line if line.strip().startswith("%%") else line.replace(";", "#59;")
                 for line in lines]
    elif kind in ("flowchart", "graph"):
        lines = [_STEREOTYPE.sub(r"«\1»", line) for line in lines]
    return "\n".join(lines)


def show_mermaid(body: str, height: str, key: str) -> None:
    if not st.session_state.get(TAB_OPEN_KEY, True):
        return
    st_mermaid(mermaid_safe(body), height=height, key=key)
