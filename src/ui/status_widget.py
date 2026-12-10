"""Hide Streamlit's running figure (the swimmer, cyclist, runner and so on).

Streamlit animates it in the top-right while a script runs, and there is no
configuration option for it. ``app.py`` imports this module before the slow
imports (LangGraph, the agents), so after a server start the CSS reaches the
browser at once instead of after several seconds of animation. ``main()``
sends the same CSS on every rerun, when the imports are cached.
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


hide_status_widget()
