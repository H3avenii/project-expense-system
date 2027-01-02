"""專案經費管理系統。執行：streamlit run app.py"""
import json
from datetime import date, timedelta
from functools import partial
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st
from PIL import Image, UnidentifiedImageError

import ai
import pipeline
import store

GREEN, GRAY = "#1F7A5C", "#B9C2BE"
HERE = Path(__file__).parent

st.set_page_config("專案經費管理系統", "🧾", layout="wide")
st.html("<style>.block-container {padding-top: 2.5rem}</style>")
st.title("專案經費管理系統")
st.caption("拍下發票，系統自動辨識、分類，並記到指定的專案")

overview, upload, ledger, accuracy = st.tabs(["專案總覽", "上傳發票", "支出明細", "準確率測試"])


def money(n) -> str:
    return f"{'-' if n < 0 else ''}${abs(int(n)):,}"


def bars(df, x, y, title):
    """單一數列的橫條圖：數值直接標在條尾，滑鼠移上去可看細節。"""
    base = alt.Chart(df).encode(
        x=alt.X(f"{x}:Q", axis=None),
        y=alt.Y(f"{y}:N", sort="-x", title=None, axis=alt.Axis(ticks=False, domain=False, labelFontSize=14)),
        tooltip=[y, alt.Tooltip(f"{x}:Q", format=",")])
    marks = base.mark_bar(color=GREEN, height=18, cornerRadiusEnd=4)
    text = base.mark_text(align="left", dx=6, fontSize=14).encode(text=alt.Text(f"{x}:Q", format=","))
    return (marks + text).properties(title=title, height=44 * len(df) + 20).configure_view(stroke=None)


def project_form(key, submit, save, name="", owner="", budget=5000, start=None, end=None):
    """新增和編輯共用的表單；save 收到五個欄位，同名時回傳 False。"""
    with st.form(key, clear_on_submit=key == "new_project"):
        a, b, c = st.columns([2, 1, 1])
        name = a.text_input("專案名稱", name)
        owner = b.text_input("負責人", owner)
        budget = c.number_input("預算（元）", min_value=1, value=budget, step=500)
        a, b = st.columns(2)
        start = a.date_input("開始日期", start or date.today())
        end = b.date_input("結束日期", end or date.today() + timedelta(days=60))
        if st.form_submit_button(submit, type="primary"):
            if not name.strip() or not owner.strip():
                st.error("請填寫專案名稱和負責人。")
            elif end < start:
                st.error("結束日期不能早於開始日期。")
            elif save(name, owner, budget, start, end):
                st.rerun()
            else:
                st.error("已經有同名的專案。")


@st.dialog("編輯專案", width="large")
def edit_project(p):
    project_form(f"edit_project_{p.id}", "儲存", partial(store.update_project, p.id),
                 p.name, p.owner, int(p.budget), p.start, p.end)


@st.dialog("刪除專案")
def delete_project(p):
    st.write("確定要刪除這個專案嗎？")
    st.text(p.name)
    if p.count:
        st.warning(f"專案內的 {p.count} 筆支出（共 {money(p.spent)}）也會一起刪除，無法復原。", icon="⚠️")
    else:
        st.caption("這個專案沒有支出紀錄。刪除後無法復原。")
    yes, no = st.columns(2)
    if yes.button("確定刪除", type="primary", width="stretch"):
        store.delete_project(p.id)
        st.session_state.pop("results", None)  # 上一批辨識結果可能屬於這個專案
        st.rerun()
    if no.button("取消", width="stretch"):
        st.rerun()


with overview:
    df = store.projects()
    if df.empty:
        st.info("還沒有專案，請先在下方建立一個。")
    for p in df.itertuples():
        with st.container(border=True):
            used = p.spent / p.budget
            head, state = st.columns([4, 1])
            head.subheader(p.name)
            head.caption(f"負責人：{p.owner}　期間：{p.start} ～ {p.end}")
            if used > 1:
                state.error(f"超支 {money(p.spent - p.budget)}", icon="🚨")
            elif used >= 0.8:
                state.warning("預算快用完", icon="⚠️")
            else:
                state.success("預算正常", icon="✅")
            a, b, c, d = st.columns(4)
            a.metric("預算", money(p.budget))
            b.metric("已用", money(p.spent))
            c.metric("剩餘", money(p.budget - p.spent))
            d.metric("待確認", f"{p.pending} / {p.count} 筆")
            st.progress(min(used, 1.0), f"已使用 {used:.1%}")
            with st.container(horizontal=True):
                if st.button("編輯", key=f"edit_btn_{p.id}", icon=":material/edit:"):
                    edit_project(p)
                if st.button("刪除", key=f"delete_btn_{p.id}", icon=":material/delete:"):
                    delete_project(p)

    with st.expander("新增專案", expanded=df.empty):
        project_form("new_project", "建立專案", store.add_project)

with upload:
    df = store.projects()
    if df.empty:
        st.info("請先到「專案總覽」建立專案。")
    else:
        names = dict(zip(df["id"], df["name"]))
        left, right = st.columns([1, 2])
        target = left.selectbox("報帳到哪個專案", list(names), format_func=names.get)
        batch = st.session_state.setdefault("batch", 0)  # 每辨識完一批就換 key，清空上傳區
        files = right.file_uploader("發票或收據照片（可一次選多張）", ["jpg", "jpeg", "png", "webp"],
                                    accept_multiple_files=True, key=f"files_{batch}")
        if not ai.has_key():
            st.warning("還沒有設定 API 金鑰，目前只能讀取有 QR Code 的電子發票。")
        if files and st.button(f"開始辨識 {len(files)} 張", type="primary"):
            results = []
            bar = st.progress(0.0, "準備中…")
            for i, f in enumerate(files):
                bar.progress(i / len(files), f"正在辨識 {f.name}（{i + 1}/{len(files)}）")
                try:
                    image = Image.open(f)
                    image.load()
                except (UnidentifiedImageError, OSError):
                    results.append((f, None, "error", "這個檔案不是可以讀取的圖片"))
                    continue
                out = pipeline.process(image)
                record = out["record"]
                if not record:
                    results.append((f, None, "error", out["error"]))
                elif dup := store.find_duplicate(record):
                    results.append((f, record, "duplicate", f"重複報帳：已經記在「{dup}」，這次不會入帳"))
                else:
                    period = df.set_index("id").loc[target]
                    pipeline.check_period(record, period["start"], period["end"])
                    store.add(record, target)
                    results.append((f, record, "saved", "；".join(filter(None, [out["error"], record["note"]]))))
            st.session_state["results"] = (names[target], results)
            st.session_state["batch"] += 1
            st.rerun()

        if "results" in st.session_state:
            project_name, results = st.session_state["results"]
            saved = [r for _, r, state, _ in results if state == "saved"]
            st.subheader(f"「{project_name}」新增 {len(saved)} 筆，共 {money(sum(r['total'] or 0 for r in saved))}")
            for f, r, state, message in results:
                with st.container(border=True):
                    pic, info = st.columns([1, 5])
                    pic.image(f, width=110)
                    if r:
                        a, b, c, d = info.columns([2, 1, 1, 1])
                        a.markdown(f"**{r['seller'] or '（未讀到店名）'}**  \n{r['items']}")
                        b.markdown(f"**{money(r['total']) if r['total'] else '金額不明'}**  \n{r['date'] or '日期不明'}")
                        c.markdown(f"{r['category']}  \n來源：{r['source']}")
                        if state == "duplicate":
                            d.error("未入帳", icon="🚫")
                        elif r["status"] == "已核對":
                            d.success("已核對", icon="✅")
                        else:
                            d.warning("待確認", icon="⚠️")
                    if not r:
                        info.error(f"{f.name}：{message}")
                    elif message:
                        info.caption(message)

with ledger:
    plist = store.projects()
    names = {None: "全部專案"} | dict(zip(plist["id"], plist["name"]))
    a, b = st.columns([2, 1], vertical_alignment="bottom")
    chosen = a.selectbox("顯示專案", list(names), format_func=names.get)
    df = store.load(chosen)
    if df.empty:
        st.info("還沒有支出紀錄。")
    else:
        b.download_button("匯出 Excel", store.to_excel(), "專案經費報表.xlsx", width="stretch")
        st.caption("可以直接修改表格。核對無誤後，把狀態改成「已核對」再按儲存。")
        shown = df.set_index("id")[["project", *store.COLUMNS]]
        text = ["seller", "items", "invoice_no", "note"]
        shown[text] = shown[text].fillna("")
        st.data_editor(shown, width="stretch", hide_index=True, key=f"edit_{chosen}", disabled=["project", "source", "note"],
            column_config={
                "project": "專案", "date": "日期", "seller": "店家", "items": "品項", "source": "資料來源",
                "invoice_no": "發票號碼", "note": "備註",
                "total": st.column_config.NumberColumn("金額", format="%d", min_value=0, step=1),
                "category": st.column_config.SelectboxColumn("分類", options=ai.CATEGORIES, required=True),
                "status": st.column_config.SelectboxColumn("狀態", options=["待確認", "已核對"], required=True)},
            column_order=["status", "project", "date", "seller", "category", "total", "items",
                          "source", "invoice_no", "note"])
        if st.button("儲存修改", type="primary"):
            edits = st.session_state[f"edit_{chosen}"]["edited_rows"]
            failed = [shown.iloc[int(i)]["seller"] for i, change in edits.items()
                      if not store.update(shown.index[int(i)], change)]
            if failed:
                st.error(f"發票號碼和其他支出重複，沒有儲存：{'、'.join(failed)}")
            else:
                st.rerun()
        spend = df.groupby("category", as_index=False)["total"].sum().rename(
            columns={"category": "分類", "total": "金額"})
        st.altair_chart(bars(spend, "金額", "分類", f"{names[chosen]}：各分類支出（元）"), width="stretch")

with accuracy:
    path = HERE / "results" / "summary.json"
    if not path.exists():
        st.info("還沒有測試結果，請執行 python evaluate.py。")
    else:
        s = json.loads(path.read_text(encoding="utf-8"))
        labels = {"invoice_no": "發票號碼", "date": "日期", "total": "金額", "category": "分類"}
        a, b, c = st.columns(3)
        a.metric("測試樣本", f"{s['samples']} 張 × {s['runs']} 次")
        b.metric("平均辨識時間", f"{s['avg_seconds']} 秒／張")
        c.metric("使用模型", s["model"])
        table = pd.DataFrame([
            {"做法": method} | {labels[f]: f"{ok} / {n}（{ok / n:.0%}）" for f, (ok, n) in fields.items()}
            for method, fields in s["accuracy"].items()])
        st.dataframe(table, hide_index=True, width="stretch")
        st.caption("樣本為自製的模擬照片（虛構店家），不是真實發票。收據沒有發票號碼，所以該欄只計算電子發票。")
        a, b = st.columns(2)
        for box, (status, (right, n)) in zip((a, b), s["review"].items()):
            box.metric(f"系統標為「{status}」", f"{n} 次", f"其中 {right} 次四個欄位全對", delta_color="off", delta_arrow="off")
        if s["errors"]:
            st.markdown("**QR Code＋AI 答錯的項目**")
            st.dataframe(pd.DataFrame(
                [[run, f, cond, labels[k], str(want), "沒讀到" if got is None else str(got)]
                 for run, f, cond, m, k, want, got in s["errors"] if m == "QR Code＋AI"],
                columns=["第幾次", "樣本", "拍攝狀況", "欄位", "標準答案", "系統結果"]),
                hide_index=True, width="stretch")
