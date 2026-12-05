"""ふたり家計簿 - くるき & あかり のシンプル家計簿 (Streamlit)

- 2人で共有: 同じURLを開けば同じデータが見える (サーバー側に保存)
- 月ごとに予算を設定し、使った分だけ予算から引かれる
- 支出と予算だけ。収入・割り勘精算はなし。記録は「払った人」だけ
- iPhone前提のシンプルUI

保存先:
- 既定: サーバー上の SQLite (data/kakeibo.db)
- 環境変数 / Secrets に DATABASE_URL (PostgreSQL) があればそちらを使う
  例: Streamlit Cloud の Secrets に DATABASE_URL = "postgresql://..."
  を入れると、アプリ再起動でもデータが消えない。
"""

import os
from datetime import date, datetime

import pandas as pd
import streamlit as st
from sqlalchemy import (
    Column,
    Integer,
    MetaData,
    String,
    Table,
    create_engine,
    select,
)

# ---------------------------------------------------------------- 基本設定
USERS = ["くるき", "あかり"]
CATEGORIES = [
    "食費",
    "外食",
    "日用品",
    "家賃・光熱費",
    "交通",
    "娯楽",
    "美容・医療",
    "その他",
]

st.set_page_config(page_title="ふたり家計簿", page_icon="💰", layout="centered")

st.markdown(
    """
    <style>
      .block-container { max-width: 560px; padding-top: 1.2rem; }
      button[kind="primary"] { min-height: 3rem; font-size: 1.1rem; }
      div[data-testid="stMetricValue"] { font-size: 1.6rem; }
      #MainMenu, footer { visibility: hidden; }
    </style>
    """,
    unsafe_allow_html=True,
)

# ---------------------------------------------------------------- パスワード
def _secret(name: str) -> str | None:
    try:
        if name in st.secrets:
            return str(st.secrets[name])
    except Exception:
        pass
    return os.environ.get(name)


APP_PASSWORD = _secret("APP_PASSWORD")
if APP_PASSWORD:
    if not st.session_state.get("authed"):
        st.title("💰 ふたり家計簿")
        pw = st.text_input("パスワード", type="password")
        if st.button("開く", type="primary", use_container_width=True):
            if pw == APP_PASSWORD:
                st.session_state["authed"] = True
                st.rerun()
            else:
                st.error("パスワードが違います")
        st.stop()

# ---------------------------------------------------------------- DB
@st.cache_resource
def get_engine():
    url = _secret("DATABASE_URL")
    if url:
        # Streamlit Cloud / Neon / Supabase などの PostgreSQL
        if url.startswith("postgres://"):
            url = "postgresql+psycopg2://" + url[len("postgres://") :]
        elif url.startswith("postgresql://"):
            url = "postgresql+psycopg2://" + url[len("postgresql://") :]
        return create_engine(url, pool_pre_ping=True)
    os.makedirs("data", exist_ok=True)
    return create_engine("sqlite:///data/kakeibo.db")


engine = get_engine()
metadata = MetaData()
expenses = Table(
    "expenses",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("spent_on", String(10), nullable=False),  # YYYY-MM-DD
    Column("amount", Integer, nullable=False),
    Column("category", String(50), nullable=False),
    Column("payer", String(50), nullable=False),
    Column("memo", String(200), nullable=False, default=""),
)
budgets = Table(
    "budgets",
    metadata,
    Column("month", String(7), primary_key=True),  # YYYY-MM
    Column("amount", Integer, nullable=False),
)
metadata.create_all(engine)


def load_month(month: str) -> pd.DataFrame:
    with engine.connect() as conn:
        rows = conn.execute(
            select(expenses).where(expenses.c.spent_on.like(f"{month}-%"))
            .order_by(expenses.c.spent_on.desc(), expenses.c.id.desc())
        ).mappings().all()
    df = pd.DataFrame(rows)
    if df.empty:
        return pd.DataFrame(
            columns=["id", "spent_on", "amount", "category", "payer", "memo"]
        )
    return df


def get_budget(month: str) -> int:
    with engine.connect() as conn:
        row = conn.execute(
            select(budgets.c.amount).where(budgets.c.month == month)
        ).first()
    return int(row[0]) if row else 0


def set_budget(month: str, amount: int) -> None:
    with engine.begin() as conn:
        exists = conn.execute(
            select(budgets.c.month).where(budgets.c.month == month)
        ).first()
        if exists:
            conn.execute(
                budgets.update().where(budgets.c.month == month)
                .values(amount=amount)
            )
        else:
            conn.execute(budgets.insert().values(month=month, amount=amount))


def add_expense(spent_on: date, amount: int, category: str, payer: str, memo: str):
    with engine.begin() as conn:
        conn.execute(
            expenses.insert().values(
                spent_on=spent_on.isoformat(),
                amount=int(amount),
                category=category,
                payer=payer,
                memo=memo.strip(),
            )
        )


def update_expense(eid: int, spent_on: date, amount: int, category: str,
                   payer: str, memo: str):
    with engine.begin() as conn:
        conn.execute(
            expenses.update().where(expenses.c.id == eid).values(
                spent_on=spent_on.isoformat(),
                amount=int(amount),
                category=category,
                payer=payer,
                memo=memo.strip(),
            )
        )


def delete_expense(eid: int):
    with engine.begin() as conn:
        conn.execute(expenses.delete().where(expenses.c.id == eid))


def yen(n: int) -> str:
    return f"¥{n:,}"


# ---------------------------------------------------------------- 月の選択
today = date.today()
if "month" not in st.session_state:
    st.session_state["month"] = today.strftime("%Y-%m")

def shift_month(month: str, delta: int) -> str:
    y, m = map(int, month.split("-"))
    m += delta
    while m < 1:
        m += 12
        y -= 1
    while m > 12:
        m -= 12
        y += 1
    return f"{y:04d}-{m:02d}"

st.title("💰 ふたり家計簿")
nav_l, nav_c, nav_r = st.columns([1, 3, 1])
with nav_l:
    if st.button("◀", use_container_width=True):
        st.session_state["month"] = shift_month(st.session_state["month"], -1)
        st.rerun()
with nav_c:
    y, m = st.session_state["month"].split("-")
    st.markdown(
        f"<h3 style='text-align:center; margin:0;'>{y}年{int(m)}月</h3>",
        unsafe_allow_html=True,
    )
with nav_r:
    if st.button("▶", use_container_width=True):
        st.session_state["month"] = shift_month(st.session_state["month"], 1)
        st.rerun()

month = st.session_state["month"]

# ---------------------------------------------------------------- 予算設定
budget = get_budget(month)
with st.expander("⚙️ 今月の予算を設定"):
    new_budget = st.number_input(
        "月の予算 (円)", min_value=0, step=1000,
        value=budget if budget else 100000, key=f"budget_input_{month}",
    )
    if st.button("予算を保存", use_container_width=True):
        set_budget(month, int(new_budget))
        st.success(f"予算を {yen(int(new_budget))} にしました")
        st.rerun()

# ---------------------------------------------------------------- 支出を追加
st.subheader("✏️ 支出を追加")
with st.form("add_form", clear_on_submit=True):
    spent_on = st.date_input("日付", value=today)
    amount = st.number_input("金額 (円)", min_value=1, step=100, value=None,
                             placeholder="例: 1500")
    category = st.selectbox("カテゴリ", CATEGORIES)
    payer = st.segmented_control("払った人", USERS, default=USERS[0])
    memo = st.text_input("メモ (任意)", placeholder="例: スーパー")
    submitted = st.form_submit_button("追加する", type="primary",
                                      use_container_width=True)
    if submitted:
        if amount is None or amount <= 0:
            st.error("金額を入れてください")
        elif payer is None:
            st.error("払った人を選んでください")
        else:
            add_expense(spent_on, int(amount), category, payer, memo)
            # 追加した支出の月へ移動して見せる
            st.session_state["month"] = spent_on.strftime("%Y-%m")
            st.success("追加しました")
            st.rerun()

# ---------------------------------------------------------------- サマリー＋一覧
# 10秒ごとに自動で読み直すので、相手が追加したら画面に反映される
@st.fragment(run_every="10s")
def summary_and_list(month: str):
    df = load_month(month)
    budget = get_budget(month)
    spent = int(df["amount"].sum()) if not df.empty else 0
    remain = budget - spent

    c1, c2, c3 = st.columns(3)
    c1.metric("予算", yen(budget))
    c2.metric("使った", yen(spent))
    c3.metric("残り", yen(remain), delta_color="off")

    if budget > 0:
        st.progress(min(spent / budget, 1.0))
        pct = spent / budget * 100
        if remain < 0:
            st.error(f"予算オーバーです ({yen(-remain)} 超過 / {pct:.0f}% 使用)")
        else:
            st.caption(f"予算の {pct:.0f}% を使用中")

    if not df.empty:
        st.subheader("👫 払った人別")
        p1, p2 = st.columns(2)
        for col, user in zip((p1, p2), USERS):
            total = int(df.loc[df["payer"] == user, "amount"].sum())
            col.metric(user, yen(total))

        st.subheader("🏷️ カテゴリ別")
        by_cat = (
            df.groupby("category")["amount"].sum().sort_values(ascending=False)
        )
        st.bar_chart(by_cat)

    st.subheader("📋 支出一覧")
    if df.empty:
        st.info("この月の支出はまだありません")
        return
    show = df.copy()
    show["spent_on"] = pd.to_datetime(show["spent_on"]).dt.strftime("%m/%d")
    show = show.rename(
        columns={
            "spent_on": "日付", "amount": "金額", "category": "カテゴリ",
            "payer": "払った人", "memo": "メモ",
        }
    )[["日付", "カテゴリ", "金額", "払った人", "メモ"]]
    st.dataframe(show, use_container_width=True, hide_index=True)


summary_and_list(month)

# ---------------------------------------------------------------- 編集・削除
df_month = load_month(month)
if not df_month.empty:
    st.subheader("🛠️ 編集・削除")
    labels = {
        int(r.id): (
            f"{r.spent_on} / {r.category} / {yen(int(r.amount))} / "
            f"{r.payer}" + (f" / {r.memo}" if r.memo else "")
        )
        for r in df_month.itertuples()
    }
    target_id = st.selectbox(
        "対象を選ぶ", list(labels.keys()), format_func=lambda i: labels[i]
    )
    row = df_month.loc[df_month["id"] == target_id].iloc[0]
    with st.form("edit_form"):
        e_date = st.date_input(
            "日付", value=datetime.strptime(row["spent_on"], "%Y-%m-%d").date(),
            key="edit_date",
        )
        e_amount = st.number_input("金額 (円)", min_value=1, step=100,
                                   value=int(row["amount"]), key="edit_amount")
        e_category = st.selectbox(
            "カテゴリ", CATEGORIES,
            index=CATEGORIES.index(row["category"]), key="edit_category",
        )
        e_payer = st.segmented_control(
            "払った人", USERS, default=row["payer"], key="edit_payer"
        )
        e_memo = st.text_input("メモ (任意)", value=row["memo"], key="edit_memo")
        if st.form_submit_button("変更を保存", use_container_width=True):
            if e_payer is None:
                st.error("払った人を選んでください")
            else:
                update_expense(target_id, e_date, int(e_amount), e_category,
                               e_payer, e_memo)
                st.success("保存しました")
                st.rerun()
    if st.button("🗑️ この支出を削除", use_container_width=True):
        delete_expense(target_id)
        st.success("削除しました")
        st.rerun()
