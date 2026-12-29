import math
import pandas as pd
import streamlit as st


def _init_coupon_state() -> list[dict]:
    if "coupon" not in st.session_state or not isinstance(st.session_state["coupon"], list):
        st.session_state["coupon"] = []
    return st.session_state["coupon"]


def _infer_default_odds(row: dict) -> float:
    for key in ("odds", "book_odds", "fair_odds"):
        val = row.get(key)
        if val is not None and pd.notna(val):
            try:
                f = float(val)
                if f > 1.0:
                    return round(f, 2)
            except (TypeError, ValueError):
                pass

    prob = row.get("prob_pct")
    if prob is not None and pd.notna(prob):
        try:
            p = float(prob)
            if 0 < p < 100:
                return round(100.0 / p, 2)
        except (TypeError, ValueError):
            pass

    return 1.50


def _make_item_key(item: dict) -> tuple:
    return (
        str(item.get("league", "")),
        str(item.get("match", "")),
        str(item.get("market", "")),
        str(item.get("settlement", "REG")),
        str(item.get("line", "")),
    )


def add_to_coupon(row: dict, book_odds: float, allow_duplicate: bool = False) -> None:
    coupon = _init_coupon_state()
    item = {
        "league": str(row.get("league", "")),
        "match": str(row.get("match", "")),
        "market": str(row.get("market", "Suma Over")),
        "settlement": str(row.get("settlement", "REG")),
        "line": row.get("line", ""),
        "odds": round(float(book_odds), 2),
        "fair_odds": row.get("fair_odds", None),
        "prob_pct": row.get("prob_pct", None),
    }

    if not allow_duplicate:
        new_key = _make_item_key(item)
        for existing in coupon:
            if _make_item_key(existing) == new_key:
                existing["odds"] = item["odds"]
                return

    coupon.append(item)


def render_top10_tab(top10_df: pd.DataFrame) -> None:
    st.subheader("Top 10")
    if top10_df is None or top10_df.empty:
        st.info("Brak pozycji w Top 10.")
        return

    display_cols = [
        c for c in ["league", "match", "market", "settlement", "line", "fair_odds", "odds", "prob_pct"]
        if c in top10_df.columns
    ]
    st.dataframe(top10_df[display_cols] if display_cols else top10_df, use_container_width=True, hide_index=True)

    st.markdown("### Dodaj pozycję do kuponu z kursem buka")
    records = top10_df.to_dict(orient="records")

    # Szybki wybór jednego meczu (wygodny na telefonie)
    options = list(range(len(records)))

    def _fmt_option(i: int) -> str:
        r = records[i]
        prob_txt = f"{float(r['prob_pct']):.1f}%" if pd.notna(r.get("prob_pct")) else "-"
        fair_txt = f"{float(r['fair_odds']):.2f}" if pd.notna(r.get("fair_odds")) else "-"
        return f"{r.get('league', '')} | {r.get('match', '')} | {r.get('market', '')} {r.get('line', '')} (prob {prob_txt}, fair {fair_txt})"

    col_sel, col_odds, col_btn = st.columns([5, 2, 2])
    with col_sel:
        selected_idx = st.selectbox(
            "Mecz z Top 10",
            options=options,
            format_func=_fmt_option,
            key="top10_selected_idx",
        )
    selected_row = records[selected_idx]
    default_odds = _infer_default_odds(selected_row)

    # Resetuj domyślny kurs tylko przy zmianie wybranego meczu
    last_idx = st.session_state.get("top10_last_idx")
    if last_idx != selected_idx:
        st.session_state["top10_book_odds_input"] = default_odds
        st.session_state["top10_last_idx"] = selected_idx
    elif "top10_book_odds_input" not in st.session_state:
        st.session_state["top10_book_odds_input"] = default_odds

    with col_odds:
        book_odds = st.number_input(
            "Kurs buka",
            min_value=1.01,
            max_value=100.0,
            step=0.01,
            format="%.2f",
            key="top10_book_odds_input",
        )
    with col_btn:
        st.write("")
        st.write("")
        if st.button("Dodaj do kuponu", use_container_width=True, key="top10_add_btn"):
            add_to_coupon(selected_row, book_odds=book_odds, allow_duplicate=False)
            st.success("Dodano do kuponu.")
            st.rerun()

    # Opcjonalnie: kompaktowa lista z przyciskiem i kursem dla każdego meczu
    with st.expander("Dodaj kilka pozycji po kolei (lista)"):
        for idx, row in enumerate(records):
            c1, c2, c3 = st.columns([5, 2, 2])
            c1.write(f"**{row.get('match', '')}** — {row.get('market', '')} {row.get('line', '')} ({row.get('settlement', 'REG')})")
            row_default = _infer_default_odds(row)
            r_odds = c2.number_input(
                f"Kurs #{idx+1}",
                min_value=1.01,
                max_value=100.0,
                step=0.01,
                value=row_default,
                format="%.2f",
                key=f"top10_list_odds_{idx}",
                label_visibility="collapsed",
            )
            if c3.button("Dodaj", key=f"top10_list_add_{idx}", use_container_width=True):
                add_to_coupon(row, book_odds=r_odds, allow_duplicate=False)
                st.rerun()


def render_coupon_tab() -> None:
    coupon = _init_coupon_state()
    st.subheader(f"Kupon ({len(coupon)})")

    if not coupon:
        st.info("Kupon jest pusty. Dodaj mecze z zakładki Top 10 lub Mecz dnia.")
        return

    df_coupon = pd.DataFrame(coupon)
    for col, default in [
        ("league", ""),
        ("match", ""),
        ("market", "Suma Over"),
        ("settlement", "REG"),
        ("line", ""),
        ("odds", 1.50),
        ("fair_odds", None),
        ("prob_pct", None),
    ]:
        if col not in df_coupon.columns:
            df_coupon[col] = default

    df_coupon["odds"] = pd.to_numeric(df_coupon["odds"], errors="coerce").fillna(1.50).clip(lower=1.01)

    # 1) Edycja bezpośrednio w tabeli (desktop / tablet)
    editable_cols = [c for c in ["league", "match", "market", "settlement", "line", "odds", "prob_pct"] if c in df_coupon.columns]
    disabled_cols = [c for c in editable_cols if c != "odds"]

    edited_df = st.data_editor(
        df_coupon[editable_cols],
        use_container_width=True,
        hide_index=True,
        num_rows="fixed",
        disabled=disabled_cols,
        column_config={
            "odds": st.column_config.NumberColumn(
                "Kurs buka",
                min_value=1.01,
                max_value=100.0,
                step=0.01,
                format="%.2f",
            ),
            "prob_pct": st.column_config.NumberColumn(
                "Prob %",
                format="%.1f",
            ),
        },
        key="coupon_table_editor",
    )

    # Synchronizacja zmian z tabeli do session_state
    table_changed = False
    for i, new_odds in enumerate(edited_df["odds"]):
        val = round(float(new_odds), 2)
        if coupon[i].get("odds") != val:
            coupon[i]["odds"] = val
            table_changed = True

    # 2) Szybka zmiana kursu i usuwanie pojedynczej pozycji (wygodne na telefonie)
    st.markdown("### Szybka zmiana kursu na kuponie")
    pos_options = list(range(len(coupon)))
    selected_pos = st.selectbox(
        "Wybierz pozycję z kuponu",
        options=pos_options,
        format_func=lambda i: f"#{i+1} {coupon[i].get('match', '')} ({coupon[i].get('market', '')} {coupon[i].get('line', '')}) — {float(coupon[i].get('odds', 1.5)):.2f}",
        key="coupon_quick_pos",
    )

    cur_item = coupon[selected_pos]
    cur_odds = float(cur_item.get("odds", 1.50))
    if st.session_state.get("coupon_quick_last_pos") != selected_pos:
        st.session_state["coupon_quick_odds"] = round(cur_odds, 2)
        st.session_state["coupon_quick_last_pos"] = selected_pos
    elif "coupon_quick_odds" not in st.session_state:
        st.session_state["coupon_quick_odds"] = round(cur_odds, 2)

    c_odds, c_save, c_del = st.columns([3, 2, 2])
    with c_odds:
        new_quick_odds = st.number_input(
            "Nowy kurs buka",
            min_value=1.01,
            max_value=100.0,
            step=0.01,
            format="%.2f",
            key="coupon_quick_odds",
        )
    with c_save:
        st.write("")
        st.write("")
        if st.button("Zapisz kurs", use_container_width=True, key="coupon_save_odds_btn"):
            coupon[selected_pos]["odds"] = round(float(new_quick_odds), 2)
            st.rerun()
    with c_del:
        st.write("")
        st.write("")
        if st.button("Usuń pozycję", use_container_width=True, key="coupon_del_pos_btn"):
            coupon.pop(selected_pos)
            st.session_state["coupon_quick_last_pos"] = None
            st.rerun()

    # Stawka, AKO, wygrana i EV względem prob_pct modelu
    stake = st.number_input("Stawka", min_value=0.0, value=10.0, step=1.0, format="%.2f", key="coupon_stake")

    odds_list = [max(1.01, float(x.get("odds", 1.50))) for x in coupon]
    ako = math.prod(odds_list) if odds_list else 0.0
    payout = stake * ako

    probs = []
    valid_probs = True
    for x in coupon:
        p = x.get("prob_pct")
        if p is None or pd.isna(p):
            valid_probs = False
            break
        probs.append(float(p) / 100.0)

    ev_pct = None
    if valid_probs and probs and ako > 0:
        joint_prob = math.prod(probs)
        ev_pct = (joint_prob * ako - 1.0) * 100.0

    m1, m2, m3 = st.columns(3)
    m1.metric("AKO", f"{ako:.2f}")
    m2.metric("Potencjalna wygrana", f"{payout:.2f}")
    m3.metric("EV kuponu", f"{ev_pct:+.1f}%" if ev_pct is not None else "brak prob_pct")

    col_clear, _ = st.columns([2, 5])
    if col_clear.button("Wyczyść kupon", key="coupon_clear_btn"):
        st.session_state["coupon"] = []
        st.rerun()

    if table_changed:
        st.rerun()


def render_tabs_with_coupon(top10_df: pd.DataFrame) -> None:
    _init_coupon_state()
    coupon_count = len(st.session_state["coupon"])
    tab_top10, tab_coupon = st.tabs(["Top 10", f"Kupon ({coupon_count})"])
    with tab_top10:
        render_top10_tab(top10_df)
    with tab_coupon:
        render_coupon_tab()
