"""ふたり家計簿 - くるき & あかり のシンプル家計簿 (Streamlit) v2

- 2人で共有: 同じURLを開けば同じデータが見える (サーバー側に保存)
- 月ごとに予算を1つ設定し、使った分だけ残りが減る
- 残り予算は「円の中の水位」で表示。水位 = 残り予算の割合
- 入力は金額・日付・メモだけ (カテゴリ / 払った人 は無し)
- 直近6ヶ月の使った金額を常時表示

保存先:
- 既定: サーバー上の SQLite (data/kakeibo.db)
- Secrets / 環境変数に DATABASE_URL (PostgreSQL) があればそちらを使う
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

st.set_page_config(page_title="ふたり家計簿", page_icon="💰", layout="centered")

st.markdown(
    """
    <style>
      @import url('https://fonts.googleapis.com/css2?family=Noto+Sans+JP:wght@400;500;700;900&display=swap');
      html, body, [class*="css"] { font-family: 'Noto Sans JP', sans-serif; }
      .block-container { max-width: 520px; padding-top: 1.4rem; padding-bottom: 2rem; }
      #MainMenu, footer, header { visibility: hidden; }
      h1.app-title {
        font-size: 1.05rem; font-weight: 700; letter-spacing: .12em;
        color: #64748b; text-align: center; margin: 0 0 .2rem 0;
      }
      .month-nav { text-align: center; font-size: 1.35rem; font-weight: 900; color: #0f2a43; }
      div.stButton > button {
        border-radius: 999px; border: 1px solid #dbe4ee; background: #fff;
        color: #0f2a43; font-weight: 700; min-height: 2.6rem;
      }
      div.stButton > button:hover { border-color: #2f7fc4; color: #2f7fc4; }
      button[kind="primary"] {
        background: #0f2a43 !important; border: none !important; color: #fff !important;
        min-height: 3.2rem; font-size: 1.05rem; border-radius: 14px !important;
      }
      .cards { display: flex; gap: 12px; margin: 4px 0 8px 0; }
      .card {
        flex: 1; background: #ffffff; border: 1px solid #e6edf4; border-radius: 16px;
        padding: 14px 16px; box-shadow: 0 2px 10px rgba(15,42,67,.05);
      }
      .card .label { font-size: .78rem; font-weight: 700; letter-spacing: .08em; color: #7c8da6; }
      .card .value { font-size: 1.45rem; font-weight: 900; color: #0f2a43; margin-top: 2px; }
      .card .value.spent { color: #d35450; }
      .section-title {
        font-size: .95rem; font-weight: 900; color: #0f2a43;
        margin: 22px 0 8px 0; letter-spacing: .04em;
      }
      .mrow { display: flex; align-items: center; gap: 10px; margin: 7px 0; }
      .mrow .mlabel { width: 3.4rem; font-size: .85rem; font-weight: 700; color: #51637a; }
      .mrow .mbar-wrap { flex: 1; background: #eef3f8; border-radius: 999px; height: 12px; overflow: hidden; }
      .mrow .mbar { height: 100%; border-radius: 999px; background: linear-gradient(90deg, #57a7dd, #2f7fc4); }
      .mrow .mbar.current { background: linear-gradient(90deg, #0f2a43, #2f7fc4); }
      .mrow .mval { width: 6.2rem; text-align: right; font-size: .88rem; font-weight: 700; color: #0f2a43; }
      div[data-testid="stExpander"] { border: 1px solid #e6edf4; border-radius: 14px; background: #fff; }
      div[data-testid="stForm"] { border: 1px solid #e6edf4; border-radius: 16px; background: #fff;
        box-shadow: 0 2px 10px rgba(15,42,67,.05); }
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
        st.markdown("<h1 class='app-title'>ふたり家計簿</h1>", unsafe_allow_html=True)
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
        if url.startswith("postgres://"):
            url = "postgresql+psycopg2://" + url[len("postgres://"):]
        elif url.startswith("postgresql://"):
            url = "postgresql+psycopg2://" + url[len("postgresql://"):]
        return create_engine(url, pool_pre_ping=True)
    os.makedirs("data", exist_ok=True)
    return create_engine("sqlite:///data/kakeibo.db")


engine = get_engine()
metadata = MetaData()
expenses = Table(
    "expenses",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("spent_on", String(10), nullable=False),
    Column("amount", Integer, nullable=False),
    Column("category", String(50), nullable=False, default=""),
    Column("payer", String(50), nullable=False, default=""),
    Column("memo", String(200), nullable=False, default=""),
)
budgets = Table(
    "budgets",
    metadata,
    Column("month", String(7), primary_key=True),
    Column("amount", Integer, nullable=False),
)
metadata.create_all(engine)


def load_all() -> pd.DataFrame:
    with engine.connect() as conn:
        rows = conn.execute(
            select(expenses).order_by(expenses.c.spent_on.desc(), expenses.c.id.desc())
        ).mappings().all()
    df = pd.DataFrame(rows)
    if df.empty:
        return pd.DataFrame(columns=["id", "spent_on", "amount", "memo"])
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
                budgets.update().where(budgets.c.month == month).values(amount=amount)
            )
        else:
            conn.execute(budgets.insert().values(month=month, amount=amount))


def add_expense(spent_on: date, amount: int, memo: str):
    with engine.begin() as conn:
        conn.execute(
            expenses.insert().values(
                spent_on=spent_on.isoformat(), amount=int(amount),
                category="", payer="", memo=memo.strip(),
            )
        )


def update_expense(eid: int, spent_on: date, amount: int, memo: str):
    with engine.begin() as conn:
        conn.execute(
            expenses.update().where(expenses.c.id == eid).values(
                spent_on=spent_on.isoformat(), amount=int(amount), memo=memo.strip(),
            )
        )


def delete_expense(eid: int):
    with engine.begin() as conn:
        conn.execute(expenses.delete().where(expenses.c.id == eid))


def yen(n: int) -> str:
    return f"¥{n:,}"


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


# ---------------------------------------------------------------- 水位サークル
def water_circle(budget: int, spent: int) -> str:
    remain = budget - spent
    if budget > 0:
        pct = max(0.0, min(1.0, remain / budget))
    else:
        pct = 0.0
    # 内円: 中心(100,100) r=86 → 上端14 / 下端186
    water_top = 186 - pct * 172
    wave_y = water_top - 8
    if remain < 0:
        color1, color2 = "#e88a87", "#d35450"
    elif pct <= 0.2:
        color1, color2 = "#f2b879", "#e08a3c"
    else:
        color1, color2 = "#6db9ec", "#2f7fc4"
    pct_label = f"{pct * 100:.0f}%"
    remain_label = yen(remain) if budget > 0 else "予算未設定"
    wave = (
        "M0,8 Q12.5,0 25,8 T50,8 T75,8 T100,8 T125,8 T150,8 T175,8 "
        "T200,8 T225,8 T250,8 T275,8 T300,8 T325,8 T350,8 T375,8 T400,8 "
        "V212 H0 Z"
    )
    return f"""
    <div style="display:flex;justify-content:center;padding:6px 0 2px 0;">
      <svg viewBox="0 0 200 200" width="270" height="270" role="img"
           style="max-width:78vw;height:auto;">
        <defs>
          <clipPath id="clip"><circle cx="100" cy="100" r="86"/></clipPath>
          <linearGradient id="water" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stop-color="{color1}"/>
            <stop offset="100%" stop-color="{color2}"/>
          </linearGradient>
        </defs>
        <circle cx="100" cy="100" r="92" fill="#ffffff"/>
        <circle cx="100" cy="100" r="86" fill="#eef5fb"/>
        <g clip-path="url(#clip)">
          <g>
            <path d="{wave}" fill="url(#water)" opacity="0.55"
                  transform="translate(0,{wave_y})">
              <animateTransform attributeName="transform" type="translate"
                values="-200,{wave_y}; 0,{wave_y}" dur="7s" repeatCount="indefinite"
                additive="replace"/>
            </path>
            <path d="{wave}" fill="url(#water)"
                  transform="translate(0,{wave_y + 3})">
              <animateTransform attributeName="transform" type="translate"
                values="0,{wave_y + 3}; -200,{wave_y + 3}" dur="4.5s"
                repeatCount="indefinite" additive="replace"/>
            </path>
            <rect x="0" y="{water_top + 6}" width="200" height="200" fill="url(#water)"/>
          </g>
        </g>
        <circle cx="100" cy="100" r="86" fill="none" stroke="#d7e5f2" stroke-width="2"/>
        <text x="100" y="86" text-anchor="middle"
              font-family="'Noto Sans JP',sans-serif" font-size="12"
              font-weight="700" fill="#51637a" letter-spacing="2">残り</text>
        <text x="100" y="118" text-anchor="middle"
              font-family="'Noto Sans JP',sans-serif" font-size="27"
              font-weight="900" fill="#0f2a43">{remain_label}</text>
        <text x="100" y="142" text-anchor="middle"
              font-family="'Noto Sans JP',sans-serif" font-size="12"
              font-weight="700" fill="#51637a">あと {pct_label}</text>
      </svg>
    </div>
    """


# ---------------------------------------------------------------- 画面
today = date.today()
if "month" not in st.session_state:
    st.session_state["month"] = today.strftime("%Y-%m")

st.markdown("<h1 class='app-title'>ふたり家計簿</h1>", unsafe_allow_html=True)

nav_l, nav_c, nav_r = st.columns([1, 3, 1])
with nav_l:
    if st.button("◀", use_container_width=True):
        st.session_state["month"] = shift_month(st.session_state["month"], -1)
        st.rerun()
with nav_c:
    y, m = st.session_state["month"].split("-")
    st.markdown(f"<div class='month-nav'>{y}年{int(m)}月</div>", unsafe_allow_html=True)
with nav_r:
    if st.button("▶", use_container_width=True):
        st.session_state["month"] = shift_month(st.session_state["month"], 1)
        st.rerun()

month = st.session_state["month"]
df_all = load_all()
df = df_all[df_all["spent_on"].str.startswith(month)] if not df_all.empty else df_all
budget = get_budget(month)
spent = int(df["amount"].sum()) if not df.empty else 0
remain = budget - spent

# 水位サークル + 予算/使った金額
st.markdown(water_circle(budget, spent), unsafe_allow_html=True)
st.markdown(
    f"""
    <div class="cards">
      <div class="card"><div class="label">予算</div>
        <div class="value">{yen(budget) if budget else '—'}</div></div>
      <div class="card"><div class="label">使った金額</div>
        <div class="value spent">{yen(spent)}</div></div>
    </div>
    """,
    unsafe_allow_html=True,
)
if budget > 0 and remain < 0:
    st.error(f"予算オーバー: {yen(-remain)} 超過しています")

with st.expander("予算を設定する"):
    new_budget = st.number_input(
        "この月の予算 (円)", min_value=0, step=1000,
        value=budget if budget else 100000, key=f"budget_input_{month}",
    )
    if st.button("保存する", use_container_width=True):
        set_budget(month, int(new_budget))
        st.rerun()

# 直近6ヶ月 (常時表示・今月基準)
st.markdown("<div class='section-title'>月ごとの支出（直近6ヶ月）</div>",
            unsafe_allow_html=True)
months6 = [shift_month(today.strftime("%Y-%m"), -i) for i in range(5, -1, -1)]
totals = {}
for mm in months6:
    if not df_all.empty:
        totals[mm] = int(df_all.loc[df_all["spent_on"].str.startswith(mm), "amount"].sum())
    else:
        totals[mm] = 0
max_total = max(totals.values()) if totals else 0
rows_html = []
for mm in months6:
    yy, mo = mm.split("-")
    w = (totals[mm] / max_total * 100) if max_total > 0 else 0
    cur = " current" if mm == today.strftime("%Y-%m") else ""
    rows_html.append(
        f"<div class='mrow'><div class='mlabel'>{int(mo)}月</div>"
        f"<div class='mbar-wrap'><div class='mbar{cur}' style='width:{w:.1f}%'></div></div>"
        f"<div class='mval'>{yen(totals[mm])}</div></div>"
    )
st.markdown("".join(rows_html), unsafe_allow_html=True)

# 支出を追加
st.markdown("<div class='section-title'>支出を追加</div>", unsafe_allow_html=True)
with st.form("add_form", clear_on_submit=True):
    amount = st.number_input("金額 (円)", min_value=1, step=100, value=None,
                             placeholder="例: 1500")
    spent_on = st.date_input("日付", value=today)
    memo = st.text_input("メモ (任意)", placeholder="例: スーパー")
    submitted = st.form_submit_button("追加する", type="primary",
                                      use_container_width=True)
    if submitted:
        if amount is None or amount <= 0:
            st.error("金額を入れてください")
        else:
            add_expense(spent_on, int(amount), memo)
            st.session_state["month"] = spent_on.strftime("%Y-%m")
            st.rerun()

# 今月の一覧 + 編集・削除 (10秒ごとに自動更新)
@st.fragment(run_every="10s")
def month_list(month: str):
    df_all = load_all()
    df = (df_all[df_all["spent_on"].str.startswith(month)]
          if not df_all.empty else df_all)
    st.markdown("<div class='section-title'>この月の支出</div>",
                unsafe_allow_html=True)
    if df.empty:
        st.info("この月の支出はまだありません")
        return
    show = df.copy()
    show["spent_on"] = pd.to_datetime(show["spent_on"]).dt.strftime("%m/%d")
    show = show.rename(columns={"spent_on": "日付", "amount": "金額", "memo": "メモ"})
    st.dataframe(show[["日付", "金額", "メモ"]], use_container_width=True,
                 hide_index=True)


month_list(month)

df_month = df
if not df_month.empty:
    with st.expander("支出を編集・削除する"):
        labels = {
            int(r.id): f"{r.spent_on} / {yen(int(r.amount))}"
                       + (f" / {r.memo}" if r.memo else "")
            for r in df_month.itertuples()
        }
        target_id = st.selectbox("対象を選ぶ", list(labels.keys()),
                                 format_func=lambda i: labels[i])
        row = df_month.loc[df_month["id"] == target_id].iloc[0]
        with st.form("edit_form"):
            e_amount = st.number_input("金額 (円)", min_value=1, step=100,
                                       value=int(row["amount"]), key="edit_amount")
            e_date = st.date_input(
                "日付",
                value=datetime.strptime(row["spent_on"], "%Y-%m-%d").date(),
                key="edit_date",
            )
            e_memo = st.text_input("メモ (任意)", value=row["memo"], key="edit_memo")
            if st.form_submit_button("変更を保存", use_container_width=True):
                update_expense(target_id, e_date, int(e_amount), e_memo)
                st.rerun()
        if st.button("この支出を削除", use_container_width=True):
            delete_expense(target_id)
            st.rerun()
