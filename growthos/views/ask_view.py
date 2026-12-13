"""Ask GrowthOS: offline question answering over the same analytics layer."""
from __future__ import annotations

import streamlit as st

from growthos import assistant as AS
from growthos.views import common as C


def _submit(q: str) -> None:
    st.session_state["ask_pending"] = q


def render() -> None:
    scope = C.current_scope()
    if not C.scope_bar(scope, "Answers honour the global filters unless your question names a period, brand, category, "
                              "channel, product, discount tier or budget; those explicit parameters override the filters for that answer only."):
        return
    m = AS.model()
    st.markdown(f"**Ask GrowthOS** · <span class='gos-small'>{m.kind}. Answers are computed by deterministic functions; "
                "nothing you type is executed as code or SQL. Works fully offline.</span>", unsafe_allow_html=True)
    hist = st.session_state.setdefault("ask_history", [])

    st.markdown("**Try a question**")
    cols = st.columns(2)
    for i, q in enumerate(AS.examples(C.conn())):
        cols[i % 2].button(q, key=f"ex_{i}", on_click=_submit, args=(q,), width="stretch")

    q = st.chat_input("Ask about profit, channels, discounts, stock or marketing tests")
    if q:
        _submit(q)
    pending = st.session_state.pop("ask_pending", None)
    if pending:
        ans = AS.ask(C.conn(), pending, scope)
        hist.append({"q": pending, "a": ans, "scope": scope, "dv": C.dv()})

    c1, _ = st.columns([1, 5])
    if c1.button("Clear history", key="ask_clear", disabled=not hist):
        st.session_state["ask_history"] = []
        st.rerun()

    for j, item in enumerate(reversed(hist)):
        a = item["a"]
        stale = item["scope"] != scope or item["dv"] != C.dv()
        with st.chat_message("user"):
            st.markdown(item["q"])
        with st.chat_message("assistant"):
            if stale:
                st.caption("⚠ Filters have changed since this answer. It reflects the earlier scope shown below; ask again to refresh.")
            st.markdown(f"**{a.conclusion}**")
            if a.figures:
                st.markdown("\n".join(f"- {f}" for f in a.figures))
            if a.choices:
                for k, ch in enumerate(a.choices):
                    st.button(ch, key=f"choice_{len(hist) - j}_{k}", on_click=_submit, args=(ch,))
            if a.supported:
                st.markdown(f"<span class='gos-small'><b>Scope:</b> {a.scope}</span>", unsafe_allow_html=True)
                if a.overrides:
                    st.markdown(f"<span class='gos-small'><b>Question parameters (override filters for this answer):</b> "
                                f"{'; '.join(a.overrides)}</span>", unsafe_allow_html=True)
                if a.next_step:
                    st.markdown(f"**Next step:** {a.next_step}")
                if a.caveat:
                    st.caption(f"Caveat: {a.caveat}")
                if a.evidence is not None and len(a.evidence):
                    with st.expander("Evidence table"):
                        C.table(a.evidence, hide_index=True, width="stretch")
                st.caption(f"Intent: {a.intent} · classifier confidence {a.confidence:.0%}")
                if a.page and st.button(f"Open {a.page} →", key=f"open_{len(hist) - j}"):
                    C.go_to(a.page)
