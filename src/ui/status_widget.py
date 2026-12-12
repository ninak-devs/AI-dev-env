"""Hide Streamlit's running figure (the swimmer, cyclist, runner and so on).

Streamlit animates it in the top-right while a script runs, and there is no
configuration option for it. ``app.py`` calls ``hide_status_widget()`` on
every run before its slow imports (LangGraph, the agents), so the CSS reaches
the browser at once: also after a server start, and after Streamlit reloads
changed modules when a source file changes (a ``git pull`` while it runs).
"""
from __future__ import annotations

import streamlit as st
from streamlit.runtime.scriptrunner import get_script_run_ctx

HIDE_STATUS_WIDGET = """
<style>
    [data-testid="stStatusWidget"] {display: none;}
</style>
"""


def hide_status_widget() -> None:
    if get_script_run_ctx() is not None:  # not when imported by plain pytest
        st.markdown(HIDE_STATUS_WIDGET, unsafe_allow_html=True)

