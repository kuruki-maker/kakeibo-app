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

import hashlib
import html
import os
from datetime import date, datetime, timedelta

import streamlit as st
from sqlalchemy import (
    Column,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    create_engine,
    select,
)

st.set_page_config(page_title="ふたり家計簿", page_icon="💰", layout="centered")

st.markdown(
    """
    <style>
      @import url('https://fonts.googleapis.com/css2?family=Noto+Sans+JP:wght@400;700;900&display=swap');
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
      .st-key-monthnav div.stButton > button {
        min-height: 2rem; height: 2rem; padding: 0; font-size: .85rem;
      }
      /* スマホでも横並びを維持する (Streamlitのカラムは狭幅で縦積みになるため) */
      .st-key-monthnav [data-testid="stHorizontalBlock"],
      .st-key-quickadd [data-testid="stHorizontalBlock"] {
        flex-wrap: nowrap !important;
      }
      .st-key-monthnav [data-testid="stColumn"],
      .st-key-quickadd [data-testid="stColumn"] {
        min-width: 0 !important;
      }
      .st-key-quickadd div.stButton > button {
        min-height: 1.9rem; padding: 0 .05rem; font-size: .68rem;
        border-radius: 10px; white-space: nowrap;
      }
      @media (max-width: 640px) {
        .st-key-monthnav div.stButton > button {
          min-height: 1.9rem; height: 1.9rem; font-size: .8rem;
        }
        .month-nav { font-size: 1.5rem !important; }
        .card .value { font-size: 1.15rem; }
        .mrow .mval { width: 5.2rem; font-size: .8rem; }
      }
      /* date_input カレンダーの曜日 (Su/Mo/...) を日本語に差し替える */
      .rdp-weekday, th[role="columnheader"], div[role="columnheader"] {
        color: transparent !important; position: relative;
      }
      .rdp-weekday::after, th[role="columnheader"]::after,
      div[role="columnheader"]::after {
        position: absolute; inset: 0; display: flex; align-items: center;
        justify-content: center; font-size: .72rem; font-weight: 700; color: #51637a;
      }
      .rdp-weekday:nth-child(1)::after, th[role="columnheader"]:nth-child(1)::after,
      div[role="columnheader"]:nth-child(1)::after { content: "日"; color: #d35450; }
      .rdp-weekday:nth-child(2)::after, th[role="columnheader"]:nth-child(2)::after,
      div[role="columnheader"]:nth-child(2)::after { content: "月"; }
      .rdp-weekday:nth-child(3)::after, th[role="columnheader"]:nth-child(3)::after,
      div[role="columnheader"]:nth-child(3)::after { content: "火"; }
      .rdp-weekday:nth-child(4)::after, th[role="columnheader"]:nth-child(4)::after,
      div[role="columnheader"]:nth-child(4)::after { content: "水"; }
      .rdp-weekday:nth-child(5)::after, th[role="columnheader"]:nth-child(5)::after,
      div[role="columnheader"]:nth-child(5)::after { content: "木"; }
      .rdp-weekday:nth-child(6)::after, th[role="columnheader"]:nth-child(6)::after,
      div[role="columnheader"]:nth-child(6)::after { content: "金"; }
      .rdp-weekday:nth-child(7)::after, th[role="columnheader"]:nth-child(7)::after,
      div[role="columnheader"]:nth-child(7)::after { content: "土"; color: #2f7fc4; }
      div[data-testid="stPopoverBody"] div.stButton > button {
        min-height: 2rem; padding: 0 .1rem; font-size: .85rem; border-radius: 8px;
      }
      div[data-testid="stPopoverBody"] button[kind="primary"] {
        min-height: 2rem !important; font-size: .85rem !important; border-radius: 8px !important;
      }
      div[data-testid="stPopover"] > div > button {
        border-radius: 12px; border: 1px solid #dbe4ee; background: #fff;
        color: #0f2a43; font-weight: 700; min-height: 2.8rem;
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
        font-size: .98rem; font-weight: 900; color: #0f2a43;
        margin: 8px 0 10px 0; letter-spacing: .05em;
        border-left: 4px solid #2f7fc4; padding-left: 9px; line-height: 1.25;
      }
      .card .value.repay { color: #b7791f; }
      .st-key-sec_visual { background: #e9f3fb; border-radius: 18px; padding: 14px 12px 8px 12px; position: relative; }
      .st-key-plan_box { background: #ffffff; border: 1px solid #e6edf4; border-radius: 16px; padding: 12px 16px; box-shadow: 0 2px 10px rgba(15,42,67,.05); margin-bottom: 8px; }
      .plan-label { font-size: .78rem; font-weight: 700; letter-spacing: .08em; color: #7c8da6; }
      .plan-value { font-size: 1.45rem; font-weight: 900; color: #0f2a43; margin-top: 2px; }
      .st-key-plan_open button { height: 52px; min-height: 52px; border-radius: 12px; font-weight: 900; font-size: 1rem; }
      .st-key-budget_tap { position: absolute; top: 299px; left: 12px; width: calc(50% - 18px); height: 82px; z-index: 5; }
      .st-key-budget_tap [data-testid="stButton"] { height: 100%; }
      .st-key-budget_tap button { width: 100%; height: 100% !important; min-height: 100%; opacity: 0 !important; background: transparent !important; border: none !important; color: transparent !important; box-shadow: none !important; cursor: pointer; }
      .st-key-piggy_tap { position: absolute; top: 72px; left: calc(50% + 28px); width: 152px; height: 232px; z-index: 5; }
      .st-key-piggy_tap [data-testid="stButton"] { height: 100%; }
      .st-key-piggy_tap button { width: 100%; height: 100% !important; min-height: 100%; opacity: 0 !important; background: transparent !important; border: none !important; color: transparent !important; box-shadow: none !important; cursor: pointer; }
      .st-key-sec_add { background: #eafaf1; border-radius: 18px; padding: 12px 14px 6px 14px; }
      .st-key-sec_repay { background: #fdf6e3; border-radius: 18px; padding: 12px 14px 6px 14px; }
      .st-key-sec_list { background: #f3eefc; border-radius: 18px; padding: 12px 14px 6px 14px; }
      .st-key-sec_months { background: #e8f6f6; border-radius: 18px; padding: 12px 14px 10px 14px; }
      /* ブタさんの吹き出し (漫画風: 太い枠+丸み+しっぽがブタさんを指す。
         高さ固定60px+余白12px=72px。overlay配置のずれ補正済み) */
      .piggy-bubble {
        --bubble-bg: #ffffff; --bubble-border: #e58aa0;
        position: relative; background: var(--bubble-bg);
        border: 2.5px solid var(--bubble-border); border-radius: 24px;
        padding: 8px 16px; margin: 0 6px 12px auto; width: 86%;
        height: 60px; box-sizing: border-box;
        display: flex; align-items: center;
        box-shadow: 0 3px 0 rgba(15,42,67,.10);
        font-size: .84rem; font-weight: 700; color: #0f2a43; line-height: 1.45;
        pointer-events: none;
      }
      .piggy-bubble::before {
        /* しっぽの外側 (枠線色) */
        content: ""; position: absolute; bottom: -16px; right: 62px;
        width: 0; height: 0;
        border-left: 13px solid transparent;
        border-right: 13px solid transparent;
        border-top: 17px solid var(--bubble-border);
        transform: rotate(14deg);
      }
      .piggy-bubble::after {
        /* しっぽの内側 (背景色で枠線を消して一体化させる) */
        content: ""; position: absolute; bottom: -10px; right: 64.5px;
        width: 0; height: 0;
        border-left: 10.5px solid transparent;
        border-right: 10.5px solid transparent;
        border-top: 14px solid var(--bubble-bg);
        transform: rotate(14deg);
      }
      .piggy-bubble.stage-happy { --bubble-bg: #fff5f8; --bubble-border: #f2789f; }
      .piggy-bubble.stage-worried { --bubble-bg: #fffaf0; --bubble-border: #d9b45c; }
      .piggy-bubble.stage-over { --bubble-bg: #eef5ff; --bubble-border: #84aede; }
      /* この月の支出テーブル (st.dataframe代替) */
      .exp-table-wrap {
        background: #ffffff; border: 1px solid #e6edf4; border-radius: 14px;
        max-height: 340px; overflow-y: auto; margin-bottom: 8px;
      }
      .exp-table { width: 100%; border-collapse: collapse; font-size: .9rem; }
      .exp-table th {
        position: sticky; top: 0; background: #f4f8fc; color: #51637a;
        font-size: .78rem; font-weight: 700; letter-spacing: .06em;
        text-align: left; padding: 8px 12px; border-bottom: 1px solid #e6edf4;
      }
      .exp-table td {
        padding: 7px 12px; border-bottom: 1px solid #eef3f8; color: #0f2a43;
      }
      .exp-table tr:last-child td { border-bottom: none; }
      .exp-table .a { text-align: right; font-variant-numeric: tabular-nums; }
      .exp-table td.d { color: #51637a; white-space: nowrap; width: 3.6rem; }
      hr.sep {
        border: none; border-top: 3px solid #c9d8e6; border-radius: 2px;
        margin: 14px 0 2px 0;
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
repayments = Table(
    "repayments",
    metadata,
    Column("month", String(7), primary_key=True),
    Column("person", String(50), primary_key=True),
    Column("amount", Integer, nullable=False),
)
piggy_uses = Table(
    "piggy_uses",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("used_on", String(10), nullable=False),
    Column("amount", Integer, nullable=False),
    Column("memo", String(200), nullable=False, default=""),
)
repayment_entries = Table(
    "repayment_entries",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("month", String(7), nullable=False),
    Column("person", String(50), nullable=False),
    Column("paid_on", String(10), nullable=False),
    Column("amount", Integer, nullable=False),
    Column("memo", String(200), nullable=False, default=""),
)
planned_expenses = Table(
    "planned_expenses",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("month", String(7), nullable=False),
    Column("amount", Integer, nullable=False),
    Column("memo", String(200), nullable=False, default=""),
)
backups_tbl = Table(
    "backups",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("created_at", String(30), nullable=False),
    Column("payload", Text, nullable=False),
)
metadata.create_all(engine)

# 旧スキーマ移行: piggy_uses に memo 列が無ければ追加する
try:
    from sqlalchemy import inspect as _inspect, text as _text
    _cols = [c["name"] for c in _inspect(engine).get_columns("piggy_uses")]
    if "memo" not in _cols:
        with engine.begin() as _conn:
            _conn.execute(_text(
                "ALTER TABLE piggy_uses ADD COLUMN memo VARCHAR(200) NOT NULL DEFAULT ''"
            ))
except Exception:
    pass


def build_backup_payload() -> str:
    import json as _json
    from datetime import datetime as _dt
    with engine.connect() as conn:
        data = {}
        for _name, _tbl in (("expenses", expenses), ("budgets", budgets),
                            ("repayments", repayments),
                            ("repayment_entries", repayment_entries),
                            ("planned_expenses", planned_expenses),
                            ("piggy_uses", piggy_uses)):
            _rows = conn.execute(select(_tbl)).mappings().all()
            data[_name] = [dict(r) for r in _rows]
    return _json.dumps(
        {"backed_up_at": _dt.now().isoformat(timespec="seconds"),
         "tables": data},
        ensure_ascii=False)


@st.cache_data(ttl=1800, show_spinner=False)
def _last_snapshot_at():
    from sqlalchemy import func as _func
    with engine.connect() as conn:
        return conn.execute(
            select(_func.max(backups_tbl.c.created_at))).scalar()


def maybe_snapshot() -> None:
    try:
        from datetime import datetime as _dt, timedelta as _td
        last = _last_snapshot_at()
        if last and _dt.fromisoformat(last) > _dt.now() - _td(hours=20):
            return
        payload = build_backup_payload()
        with engine.begin() as conn:
            conn.execute(backups_tbl.insert().values(
                created_at=_dt.now().isoformat(timespec="seconds"),
                payload=payload))
        _last_snapshot_at.clear()
    except Exception:
        pass


def _load_all_db() -> list:
    """全支出を dict のリストで返す (pandas不使用で起動を速くする)。"""
    with engine.connect() as conn:
        rows = conn.execute(
            select(expenses.c.id, expenses.c.spent_on, expenses.c.amount,
                   expenses.c.memo)
            .order_by(expenses.c.spent_on.desc(), expenses.c.id.desc())
        ).mappings().all()
    return [dict(r) for r in rows]


@st.cache_data(ttl=15, show_spinner=False)
def _load_all_cached() -> list:
    return _load_all_db()


def load_all() -> list:
    return list(_load_all_cached())


def month_rows(rows: list, month: str) -> list:
    return [r for r in rows if str(r["spent_on"]).startswith(month)]


def rows_total(rows: list) -> int:
    return sum(int(r["amount"]) for r in rows)


DEFAULT_BUDGET = 50000


def get_budget(month: str) -> int:
    # キャッシュ済みの予算一覧から引く (個別クエリはしない)
    for r in _budget_rows():
        if r["month"] == month:
            return int(r["amount"])
    return DEFAULT_BUDGET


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
    _budget_rows.clear()


@st.cache_data(ttl=15, show_spinner=False)
def _legacy_repayments(month: str) -> dict:
    """旧形式の合計入力分を2人分まとめて1クエリで取る。"""
    with engine.connect() as conn:
        rows = conn.execute(
            select(repayments.c.person, repayments.c.amount).where(
                repayments.c.month == month)
        ).all()
    return {r[0]: int(r[1]) for r in rows}


def get_repayment(month: str, person: str) -> int:
    return _legacy_repayments(month).get(person, 0)


def set_repayment(month: str, person: str, amount: int) -> None:
    with engine.begin() as conn:
        exists = conn.execute(
            select(repayments.c.month).where(
                repayments.c.month == month, repayments.c.person == person
            )
        ).first()
        if exists:
            conn.execute(
                repayments.update().where(
                    repayments.c.month == month, repayments.c.person == person
                ).values(amount=int(amount))
            )
        else:
            conn.execute(
                repayments.insert().values(
                    month=month, person=person, amount=int(amount)
                )
            )
    _legacy_repayments.clear()


@st.cache_data(ttl=15, show_spinner=False)
def _repayment_entries_month(month: str):
    """返済明細を2人分まとめて1クエリで取る。"""
    with engine.connect() as conn:
        rows = conn.execute(
            select(repayment_entries).where(
                repayment_entries.c.month == month,
            ).order_by(repayment_entries.c.paid_on, repayment_entries.c.id)
        ).mappings().all()
    return [dict(r) for r in rows]


def load_repayment_entries(month: str, person: str):
    return [e for e in _repayment_entries_month(month)
            if e["person"] == person]


def repayment_total(month: str, person: str) -> int:
    entries_sum = sum(int(e["amount"])
                      for e in load_repayment_entries(month, person))
    return get_repayment(month, person) + entries_sum


def add_repayment_entry(person: str, paid_on, amount: int, memo: str) -> None:
    with engine.begin() as conn:
        conn.execute(repayment_entries.insert().values(
            month=paid_on.strftime("%Y-%m"), person=person,
            paid_on=paid_on.isoformat(), amount=int(amount),
            memo=memo or ""))
    _repayment_entries_month.clear()


@st.cache_data(ttl=15, show_spinner=False)
def load_planned(month: str):
    with engine.connect() as conn:
        rows = conn.execute(
            select(planned_expenses).where(
                planned_expenses.c.month == month
            ).order_by(planned_expenses.c.id)
        ).mappings().all()
    return [dict(r) for r in rows]


def planned_total(month: str) -> int:
    return sum(int(e["amount"]) for e in load_planned(month))


def add_planned(month: str, amount: int, memo: str) -> None:
    with engine.begin() as conn:
        conn.execute(planned_expenses.insert().values(
            month=month, amount=int(amount), memo=memo or ""))
    load_planned.clear()


def delete_planned(entry_id: int) -> None:
    with engine.begin() as conn:
        conn.execute(planned_expenses.delete().where(
            planned_expenses.c.id == entry_id))
    load_planned.clear()


def delete_repayment_entry(entry_id: int) -> None:
    with engine.begin() as conn:
        conn.execute(repayment_entries.delete().where(
            repayment_entries.c.id == entry_id))
    _repayment_entries_month.clear()


def piggy_total(rows_all: list, current_month: str) -> int:
    """確定した過去月について、予算 - 使った金額 (プラス分のみ) の累積。"""
    rows = _budget_rows()
    total = 0
    for r in rows:
        mm = r["month"]
        if mm >= current_month:
            continue  # 今月以降はまだ確定していないので入れない
        spent_mm = rows_total(month_rows(rows_all, mm))
        diff = int(r["amount"]) - spent_mm
        if diff > 0:
            total += diff
    return total - total_piggy_used()


@st.cache_data(ttl=15, show_spinner=False)
def _budget_rows():
    with engine.connect() as conn:
        rows = conn.execute(select(budgets)).mappings().all()
    return [dict(r) for r in rows]


@st.cache_data(ttl=15, show_spinner=False)
def total_piggy_used() -> int:
    with engine.connect() as conn:
        row = conn.execute(select(piggy_uses.c.amount)).all()
    return sum(int(r[0]) for r in row)


def add_piggy_use(amount: int, memo: str = "") -> None:
    with engine.begin() as conn:
        conn.execute(
            piggy_uses.insert().values(
                used_on=date.today().isoformat(), amount=int(amount), memo=memo
            )
        )
    total_piggy_used.clear()
    load_piggy_uses.clear()


@st.cache_data(ttl=15, show_spinner=False)
def load_piggy_uses(limit: int = 20):
    try:
        with engine.connect() as conn:
            rows = conn.execute(
                select(piggy_uses).order_by(piggy_uses.c.id.desc()).limit(limit)
            ).mappings().all()
        return [dict(r) for r in rows]
    except Exception:
        return []


def add_expense(spent_on: date, amount: int, memo: str):
    with engine.begin() as conn:
        conn.execute(
            expenses.insert().values(
                spent_on=spent_on.isoformat(), amount=int(amount),
                category="", payer="", memo=memo.strip(),
            )
        )
    _load_all_cached.clear()


def update_expense(eid: int, spent_on: date, amount: int, memo: str):
    with engine.begin() as conn:
        conn.execute(
            expenses.update().where(expenses.c.id == eid).values(
                spent_on=spent_on.isoformat(), amount=int(amount), memo=memo.strip(),
            )
        )
    _load_all_cached.clear()


def delete_expense(eid: int):
    with engine.begin() as conn:
        conn.execute(expenses.delete().where(expenses.c.id == eid))
    _load_all_cached.clear()


def yen(n: int) -> str:
    return f"¥{n:,}"


def sep():
    st.markdown("<hr class='sep'>", unsafe_allow_html=True)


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


# ---------------------------------------------------------------- 分析コメント
# 使い道メモのキーワードでカテゴリ分類する (判定順序が大事:
# 猫カフェ→娯楽を飲食のカフェより先に、コスメ→美容を娯楽のコスより先に判定)
CATEGORIES = [
    ("交通費", ["交通費", "高速", "駐車場", "ガソリン", "電車", "バス",
                "タクシー", "ETC", "新幹線"]),
    ("美容", ["エクステ", "マツパ", "カラコン", "レブロン", "コスメ",
              "美容", "ネイル", "化粧"]),
    ("娯楽", ["ゲーセン", "猫カフェ", "コスプレ", "コス", "ゲーム",
              "映画", "カラオケ"]),
    ("飲食", ["ラーメン", "カフェ", "コンビニ", "マック", "スタバ",
              "コーラ", "ファンタ", "ケーキ", "パフェ", "ゴンチャ",
              "トリキ", "居酒屋", "レストラン", "ごはん", "お菓子",
              "マシュマロ", "アイス", "パン", "弁当"]),
    ("買い物", ["ドンキ", "ウエルシア", "スーパー", "マスク", "買い物",
                "Amazon", "イオン"]),
]


def classify_memo(memo: str) -> str:
    text = memo or ""
    for name, keywords in CATEGORIES:
        if any(k in text for k in keywords):
            return name
    return "その他"


def category_totals(rows: list) -> dict:
    totals: dict = {}
    for row in rows or []:
        cat = classify_memo(str(row["memo"]))
        totals[cat] = totals.get(cat, 0) + int(row["amount"])
    return totals


def piggy_stage(budget: int, spent: int) -> str:
    """予算の残り具合でブタさんの状態を決める (水槽の色条件と揃える)。"""
    if budget <= 0:
        return "normal"
    remain = budget - spent
    if remain < 0:
        return "over"
    pct = remain / budget
    if pct <= 0.2:
        return "worried"
    if pct <= 0.5:
        return "normal"
    return "happy"


def _daily_seed(month: str) -> int:
    """日付 (JST) と月から、その日固定のシードを作る (コメントは1日1回更新)。"""
    jst_today = (datetime.utcnow() + timedelta(hours=9)).date()
    digest = hashlib.sha256(
        f"{jst_today.isoformat()}|{month}".encode()).hexdigest()
    return int(digest[:8], 16)


def piggy_comment(month: str, rows: list, budget: int, spent: int) -> str:
    """ブタさんの吹き出し用コメント (最大2行、<br>区切り)。

    使い道をアナライズし、日付シードで「どの切り口で言うか」を決める。
    同じ日は同じ切り口・同じ言い回しになり、翌日になると切り口が変わる
    (金額は常に最新の実データ)。使い道の傾向が同じなら似たコメントになる。
    """
    stage = piggy_stage(budget, spent)
    if spent <= 0 or not rows:
        return "この月はまだ支出がないブー<br>のんびりいこうね✨"
    seed = _daily_seed(month)
    totals = category_totals(rows)
    ranked = sorted(totals.items(), key=lambda kv: -kv[1])
    top_cat, top_amt = ranked[0]
    pct = top_amt / spent * 100 if spent > 0 else 0

    angles = []
    if pct >= 40:
        angles.append(f"{top_cat}に{yen(top_amt)}（{pct:.0f}%）、使いすぎかも…")
    else:
        angles.append([
            f"{top_cat}に{yen(top_amt)}、全体の{pct:.0f}%だよ",
            f"一番多いのは{top_cat}で{yen(top_amt)}だブー",
        ][seed % 2])
    if len(ranked) > 1:
        angles.append(f"2番目は{ranked[1][0]}で{yen(ranked[1][1])}だね")
    biggest = max(rows, key=lambda r: int(r["amount"]))
    angles.append(
        f"一番大きいのは{html.escape(str(biggest['memo']))}の"
        f"{yen(int(biggest['amount']))}だブー")
    counts: dict = {}
    for r in rows:
        c = classify_memo(str(r["memo"]))
        counts[c] = counts.get(c, 0) + 1
    freq_cat, freq_n = max(counts.items(), key=lambda kv: kv[1])
    if freq_n >= 3:
        angles.append(f"{freq_cat}は{freq_n}回も使ってるよ")
    akari = sum(int(r["amount"]) for r in rows if "あかり" in str(r["memo"]))
    if akari > 0:
        angles.append(f"あかり分が{yen(akari)}、全体の{akari / spent * 100:.0f}%だよ")
    today = date.today()
    if month == today.strftime("%Y-%m") and today.day > 1:
        angles.append(f"1日平均{yen(spent // today.day)}ペースで使ってるブー")
    line1 = angles[seed % len(angles)]

    remain = budget - spent
    if remain < 0:
        line2 = [
            f"{yen(-remain)}オーバーだブー（＞＜）",
            f"予算を{yen(-remain)}超えちゃったブー…",
        ][seed % 2]
    elif month == today.strftime("%Y-%m"):
        if today.month == 12:
            next_first = date(today.year + 1, 1, 1)
        else:
            next_first = date(today.year, today.month + 1, 1)
        days_left = (next_first - today).days
        per_day = remain // days_left if days_left > 0 else remain
        if stage == "worried":
            line2 = [
                f"残り少ないブー…1日{yen(per_day)}ペースだよ",
                f"あと{days_left}日、1日{yen(per_day)}で乗り切ろうブー",
            ][seed % 2]
        elif stage == "happy":
            line2 = [
                f"あと{days_left}日、1日{yen(per_day)}ペースで余裕だブー✨",
                f"まだ余裕あるブー✨1日{yen(per_day)}使えるよ",
            ][seed % 2]
        else:
            line2 = [
                f"あと{days_left}日、1日{yen(per_day)}ペースだよ",
                f"残り{yen(remain)}、あと{days_left}日だブー",
            ][seed % 2]
    elif month < today.strftime("%Y-%m"):
        line2 = "予算内におさまったよ、えらいブー✨"
    elif len(ranked) > 1:
        line2 = f"次は{ranked[1][0]}が{yen(ranked[1][1])}だね"
    else:
        line2 = "この調子でいこうブー"
    return f"{line1}<br>{line2}"


def _piggy_svg(stage: str) -> str:
    """貯金箱のブタさん (正面顔)。状態で色・表情が変わる。配置・サイズは元のまま。"""
    palettes = {
        #            体          輪郭        鼻/耳の中     鼻の穴/投入口  ほっぺ
        "happy":   ("#ffb7c9", "#f2789f", "#ffd3de", "#c94f7c", "#ff8fab"),
        "normal":  ("#f9c3d0", "#e58aa0", "#fbd9e1", "#c96b84", "#f6a8bc"),
        "worried": ("#f3d7dd", "#d9a3b2", "#f8e6ea", "#b07d8d", "#eec3cd"),
        "over":    ("#c3d9f2", "#84aede", "#dcebfb", "#5b84b8", "#a9c8ee"),
    }
    body, stroke, snout, dark, cheek = palettes.get(stage, palettes["normal"])
    ink = "#0f2a43"
    drop = ('<path d="M0,-9 C4,-2 6,2 6,5 a6,6 0 1 1 -12,0 '
            'C-6,2 -4,-2 0,-9 Z" fill="{c}" transform="translate({x},{y})"/>')
    sparkle = ('<path d="M0,-7 L1.8,-1.8 L7,0 L1.8,1.8 L0,7 L-1.8,1.8 '
               'L-7,0 L-1.8,-1.8 Z" fill="#f6c453" '
               'transform="translate({x},{y})"/>')
    cheeks = (
        f'<ellipse cx="35" cy="71" rx="6.5" ry="4.2" fill="{cheek}" opacity=".8"/>'
        f'<ellipse cx="85" cy="71" rx="6.5" ry="4.2" fill="{cheek}" opacity=".8"/>'
    )
    if stage == "happy":
        face = (
            f'<path d="M37,60 Q44,51 51,60" fill="none" stroke="{ink}" '
            'stroke-width="3" stroke-linecap="round"/>'
            f'<path d="M69,60 Q76,51 83,60" fill="none" stroke="{ink}" '
            'stroke-width="3" stroke-linecap="round"/>'
            + cheeks
            + f'<path d="M54,85 Q60,92 66,85 Q60,88 54,85 Z" fill="{dark}"/>'
            + sparkle.format(x=14, y=34) + sparkle.format(x=106, y=28)
        )
    elif stage == "worried":
        face = (
            f'<path d="M37,50 Q44,45 51,49" fill="none" stroke="{ink}" '
            'stroke-width="2.5" stroke-linecap="round"/>'
            f'<path d="M69,49 Q76,45 83,50" fill="none" stroke="{ink}" '
            'stroke-width="2.5" stroke-linecap="round"/>'
            f'<circle cx="44" cy="59" r="3" fill="{ink}"/>'
            f'<circle cx="76" cy="59" r="3" fill="{ink}"/>'
            + cheeks
            + f'<path d="M53,88 q3.5,-3.5 7,0 q3.5,3.5 7,0" fill="none" '
            f'stroke="{ink}" stroke-width="2.5" stroke-linecap="round"/>'
            + drop.format(c="#7ec3ee", x=15, y=38)
        )
    elif stage == "over":
        face = (
            f'<path d="M37,53 L48,59 L37,65" fill="none" stroke="{ink}" '
            'stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/>'
            f'<path d="M83,53 L72,59 L83,65" fill="none" stroke="{ink}" '
            'stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/>'
            + cheeks
            + f'<path d="M53,88 q3.5,-4 7,0 q3.5,4 7,0" fill="none" '
            f'stroke="{ink}" stroke-width="2.5" stroke-linecap="round"/>'
            + drop.format(c="#5aa9e6", x=14, y=36)
            + drop.format(c="#5aa9e6", x=106, y=32)
            + drop.format(c="#5aa9e6", x=98, y=52)
        )
    else:  # normal
        face = (
            f'<circle cx="44" cy="58" r="3.4" fill="{ink}"/>'
            f'<circle cx="76" cy="58" r="3.4" fill="{ink}"/>'
            '<circle cx="45.2" cy="56.8" r="1.1" fill="#ffffff"/>'
            '<circle cx="77.2" cy="56.8" r="1.1" fill="#ffffff"/>'
            + cheeks
            + f'<path d="M55,86 Q60,90 65,86" fill="none" stroke="{ink}" '
            'stroke-width="2.5" stroke-linecap="round"/>'
        )
    return f"""
      <svg viewBox="0 0 120 108" width="104" height="94" role="img"
           style="max-width:30vw;height:auto;">
        <circle cx="60" cy="10" r="8" fill="#f6c453" stroke="#dda92e" stroke-width="2"/>
        <text x="60" y="14.5" text-anchor="middle" font-size="9" font-weight="900"
              fill="#8a6410" font-family="'Noto Sans JP',sans-serif">¥</text>
        <path d="M23,72 q-11,1 -10,-7 q1,-7 8,-6 q6,1 4,6" fill="none"
              stroke="{stroke}" stroke-width="3" stroke-linecap="round"/>
        <ellipse cx="42" cy="97" rx="9" ry="5.5" fill="{body}" stroke="{stroke}" stroke-width="2"/>
        <ellipse cx="78" cy="97" rx="9" ry="5.5" fill="{body}" stroke="{stroke}" stroke-width="2"/>
        <path d="M31,47 Q22,29 37,30 Q45,35 42,47 Q36,51 31,47 Z"
              fill="{body}" stroke="{stroke}" stroke-width="2" stroke-linejoin="round"/>
        <path d="M89,47 Q98,29 83,30 Q75,35 78,47 Q84,51 89,47 Z"
              fill="{body}" stroke="{stroke}" stroke-width="2" stroke-linejoin="round"/>
        <path d="M33,43 Q29,34 36,34 Q40,38 38,44 Q35,46 33,43 Z" fill="{snout}"/>
        <path d="M87,43 Q91,34 84,34 Q80,38 82,44 Q85,46 87,43 Z" fill="{snout}"/>
        <ellipse cx="60" cy="67" rx="40" ry="32" fill="{body}" stroke="{stroke}" stroke-width="2"/>
        <rect x="47" y="32" width="26" height="5.5" rx="2.75" fill="{dark}"/>
        <ellipse cx="60" cy="72" rx="13" ry="9.5" fill="{snout}" stroke="{stroke}" stroke-width="2"/>
        <ellipse cx="55.5" cy="72" rx="1.9" ry="2.7" fill="{dark}"/>
        <ellipse cx="64.5" cy="72" rx="1.9" ry="2.7" fill="{dark}"/>
        {face}
      </svg>
    """


# ---------------------------------------------------------------- 水位サークル
def visual_block(budget: int, spent: int, piggy: int, planned: int = 0,
                 bubble: str = "") -> str:
    """水位サークル + 貯金箱 を横並びにしたメインビジュアル。"""
    remain = budget - spent
    if budget > 0:
        pct = max(0.0, min(1.0, remain / budget))
    else:
        pct = 0.0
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
    circle_svg = f"""
      <svg viewBox="0 0 200 200" width="205" height="205" role="img"
           style="max-width:56vw;height:auto;">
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
          <path d="{wave}" fill="url(#water)" opacity="0.55"
                transform="translate(0,{wave_y})">
            <animateTransform attributeName="transform" type="translate"
              values="-200,{wave_y}; 0,{wave_y}" dur="7s" repeatCount="indefinite"/>
          </path>
          <path d="{wave}" fill="url(#water)"
                transform="translate(0,{wave_y + 3})">
            <animateTransform attributeName="transform" type="translate"
              values="0,{wave_y + 3}; -200,{wave_y + 3}" dur="4.5s"
              repeatCount="indefinite"/>
          </path>
          <rect x="0" y="{water_top + 6}" width="200" height="200" fill="url(#water)"/>
        </g>
        <circle cx="100" cy="100" r="86" fill="none" stroke="#d7e5f2" stroke-width="2"/>
        <text x="100" y="86" text-anchor="middle"
              font-family="'Noto Sans JP',sans-serif" font-size="12"
              font-weight="700" fill="#51637a" letter-spacing="2">残り</text>
        <text x="100" y="118" text-anchor="middle"
              font-family="'Noto Sans JP',sans-serif" font-size="26"
              font-weight="900" fill="#0f2a43">{remain_label}</text>
        <text x="100" y="142" text-anchor="middle"
              font-family="'Noto Sans JP',sans-serif" font-size="12"
              font-weight="700" fill="#51637a">あと {pct_label}</text>
        <text x="100" y="164" text-anchor="middle"
              font-family="'Noto Sans JP',sans-serif" font-size="13"
              font-weight="700" fill="#51637a">{f"（実質：{yen(remain - planned)}）" if budget > 0 else ""}</text>
      </svg>
    """
    stage = piggy_stage(budget, spent)
    piggy_svg = _piggy_svg(stage)
    bubble_html = (
        f"<div class='piggy-bubble stage-{stage}'>{bubble}</div>"
        if bubble else ""
    )
    return f"""
    {bubble_html}
    <div style="display:flex;align-items:center;justify-content:center;gap:2px;padding:4px 0 0 0;">
      <div>{circle_svg}</div>
      <div style="text-align:center;min-width:112px;">
        <div style="font-size:.72rem;font-weight:700;letter-spacing:.1em;color:#c96b84;">貯金箱</div>
        <div style="font-size:1.28rem;font-weight:900;color:#0f2a43;margin:1px 0 0 0;">{yen(piggy)}</div>
        <div>{piggy_svg}</div>
      </div>
    </div>
    """

# ---------------------------------------------------------------- 画面
today = date.today()
if "month" not in st.session_state:
    st.session_state["month"] = today.strftime("%Y-%m")

st.markdown("<h1 class='app-title'>ふたり家計簿</h1>", unsafe_allow_html=True)

DB_IS_POSTGRES = engine.url.drivername.startswith("postgresql")
if DB_IS_POSTGRES:
    st.caption("💾 データベースに保存されています（再起動しても消えません）")
else:
    st.warning("⚠️ いまは一時保存モードです。アプリが再起動するとデータが消えてしまいます")

with st.container(key="monthnav"):
    nav_l, nav_c, nav_r = st.columns([1, 4, 1])
    with nav_l:
        if st.button("◀", use_container_width=True, key="nav_prev"):
            st.session_state["month"] = shift_month(st.session_state["month"], -1)
            st.rerun()
    with nav_c:
        y, m = st.session_state["month"].split("-")
        st.markdown(
            f"<div class='month-nav' style='font-size:1.75rem;padding-top:0;'>"
            f"{y}年{int(m)}月</div>",
            unsafe_allow_html=True,
        )
    with nav_r:
        if st.button("▶", use_container_width=True, key="nav_next"):
            st.session_state["month"] = shift_month(st.session_state["month"], 1)
            st.rerun()

month = st.session_state["month"]
df_all = load_all()
df = month_rows(df_all, month)
budget = get_budget(month)
spent = rows_total(df)
remain = budget - spent

# 水位サークル + 予算/使った金額 (5秒ごとに自動更新)
@st.fragment(run_every=60)
def live_visual(month: str):
    df_all_m = load_all()
    df_m = month_rows(df_all_m, month)
    budget_m = get_budget(month)
    spent_m = rows_total(df_m)
    piggy_m = piggy_total(df_all_m, date.today().strftime("%Y-%m"))
    planned_m = planned_total(month)
    st.markdown(
        visual_block(budget_m, spent_m, piggy_m, planned_m,
                     bubble=piggy_comment(month, df_m, budget_m, spent_m)),
        unsafe_allow_html=True)
    if st.button("貯金箱を使う", key="piggy_tap"):
        piggy_use_dialog()
    st.markdown(
        f"""
        <div class="cards">
          <div class="card"><div class="label">予算</div>
            <div class="value">{yen(budget_m) if budget_m else '—'}</div></div>
          <div class="card"><div class="label">使った金額</div>
            <div class="value spent">{yen(spent_m)}</div></div>
        </div>
        """,
        unsafe_allow_html=True,
    )
    with st.container(key="plan_box"):
        c_plan, c_btn = st.columns([3, 1], vertical_alignment="center")
        with c_plan:
            st.markdown(
                f'<div class="plan-label">今月使用予定</div>'
                f'<div class="plan-value">{yen(planned_m)}</div>',
                unsafe_allow_html=True,
            )
        with c_btn:
            if st.button("予定", key="plan_open", use_container_width=True):
                planned_dialog(month)
    if st.button("予算", key="budget_tap"):
        planned_dialog(month)
    if budget_m > 0 and budget_m - spent_m < 0:
        st.error(f"予算オーバー: {yen(spent_m - budget_m)} 超過しています")


@st.dialog("今月使用予定")
def planned_dialog(target_month: str):
    items = load_planned(target_month)
    st.write(f"合計: **{yen(planned_total(target_month))}**")
    if items:
        for it in items:
            c1, c2 = st.columns([4, 1])
            with c1:
                line = yen(int(it["amount"]))
                if it["memo"]:
                    line += f" / {it['memo']}"
                st.write(line)
            with c2:
                if st.button("削除", key=f"pdel_{it['id']}"):
                    delete_planned(int(it["id"]))
                    st.rerun()
    else:
        st.info("まだ登録がありません")
    st.divider()
    amt = st.number_input("金額", min_value=0, step=100, value=None,
                          key="plan_amount")
    memo = st.text_input("内容", key="plan_memo")
    if st.button("追加する", type="primary", use_container_width=True):
        if not amt or amt <= 0:
            st.error("金額を入れてください")
        else:
            add_planned(target_month, int(amt), memo)
            st.rerun()


@st.dialog("貯金箱から使う")
def piggy_use_dialog():
    bal = piggy_total(load_all(), date.today().strftime("%Y-%m"))
    st.write(f"いまの貯金箱: **{yen(bal)}**")
    amt = st.number_input("使う金額", min_value=0, step=100, value=None,
                          key="piggy_use_amount")
    memo = st.text_input("使い道", key="piggy_use_memo")
    if st.button("この金額を引く", type="primary", use_container_width=True):
        if not amt or amt <= 0:
            st.error("金額を入れてください")
        elif amt > bal:
            st.error(f"貯金箱の残高 ({yen(bal)}) を超えています")
        else:
            add_piggy_use(int(amt), memo)
            st.rerun()
    st.divider()
    st.markdown("**残高を手動で変更する**")
    new_bal = st.number_input("新しい残高", min_value=0, step=100, value=None,
                              key="piggy_set_amount")
    if st.button("残高を変更する", use_container_width=True):
        if new_bal is None:
            st.error("金額を入れてください")
        elif int(new_bal) == bal:
            st.info("いまの残高と同じです")
        else:
            # 残高 = 余りの累積 - 使った累積 なので、差分を使った分として記録する
            add_piggy_use(bal - int(new_bal), "残高の手動調整")
            st.rerun()
    uses = load_piggy_uses()
    if uses:
        st.markdown("**使用記録**")
        for u in uses:
            amt_u = int(u["amount"])
            amt_label = yen(amt_u) if amt_u >= 0 else f"＋{yen(-amt_u)}"
            line = f"- {u['used_on']} / {amt_label}"
            if u["memo"]:
                line += f" / {u['memo']}"
            st.markdown(line)


with st.container(key="sec_visual"):
    live_visual(month)

    with st.expander("予算を設定する"):
        new_budget = st.number_input(
            "この月の予算 (円)", min_value=0, step=1000,
            value=budget if budget else 50000, key=f"budget_input_{month}",
        )
        if st.button("保存する", use_container_width=True):
            set_budget(month, int(new_budget))
            st.rerun()


_AMT_HTML = """
<div class="amt-label">金額</div>
<input id="display" type="text" inputmode="numeric" autocomplete="off">
<div class="amt-row">
  <button type="button" data-add="1">+1円</button>
  <button type="button" data-add="10">+10円</button>
  <button type="button" data-add="100">+100円</button>
  <button type="button" data-add="1000">+1,000円</button>
  <button type="button" data-add="10000">+1万円</button>
  <button type="button" id="clear">消す</button>
</div>
"""

_AMT_CSS = """
.amt-label { font-size: .82rem; font-weight: 600; color: #33475e; margin-bottom: 4px;
  font-family: 'Noto Sans JP', -apple-system, sans-serif; }
#display { width: 100%; box-sizing: border-box; font-size: 1.15rem; font-weight: 700;
  color: #0f2a43; padding: 9px 12px; border: 1px solid #d7e0ea; border-radius: 10px;
  background: #fff; outline: none; font-family: 'Noto Sans JP', -apple-system, sans-serif; }
#display:focus { border-color: #2f7fc4; box-shadow: 0 0 0 2px rgba(47,127,196,.18); }
.amt-row { display: flex; gap: 6px; margin-top: 8px; }
.amt-row button { flex: 1; padding: 8px 0; font-size: .8rem; font-weight: 700; color: #17507e;
  background: #eef5fb; border: 1px solid #cfe1f0; border-radius: 10px; cursor: pointer;
  -webkit-tap-highlight-color: transparent; touch-action: manipulation; user-select: none;
  font-family: 'Noto Sans JP', -apple-system, sans-serif; }
.amt-row button:active { background: #d9ebfa; }
.amt-row #clear { flex: .62; color: #8a97a5; background: #f4f7fa; border-color: #e0e7ee; }
"""

_AMT_JS = """
export default function(component) {
  const { setStateValue, parentElement, data } = component;
  if (parentElement.__amtInit) return;
  parentElement.__amtInit = true;
  let value = (data && typeof data.value === 'number') ? data.value : 0;
  const display = parentElement.querySelector('#display');
  const fmt = (n) => n ? n.toLocaleString('ja-JP') : '';
  const render = () => { display.value = fmt(value); };
  const send = () => setStateValue('value', value);
  render();
  parentElement.querySelectorAll('[data-add]').forEach((b) => {
    b.addEventListener('click', () => {
      value = Math.max(0, value + parseInt(b.dataset.add, 10));
      render();
      send();
    });
  });
  parentElement.querySelector('#clear').addEventListener('click', () => {
    value = 0; render(); send();
  });
  display.addEventListener('input', () => {
    const d = display.value.replace(/[^0-9]/g, '');
    value = d ? parseInt(d, 10) : 0;
    send();
  });
  display.addEventListener('blur', render);
}
"""

_amount_input = st.components.v2.component(
    "amount_input", html=_AMT_HTML, css=_AMT_CSS, js=_AMT_JS
)

_CD_HTML = """<div id="cd">60</div><div id="spin"></div>"""

_CD_CSS = """
#cd { position: fixed; top: 3px; left: 6px; font-size: 10px; line-height: 1;
  color: rgba(110, 128, 145, .8); font-family: monospace; z-index: 999999;
  pointer-events: none; }
#spin { position: fixed; top: 10px; left: 50%; margin-left: -15px;
  width: 30px; height: 30px; border-radius: 50%;
  border: 4px solid rgba(47, 127, 196, .25); border-top-color: #2f7fc4;
  background: rgba(255, 255, 255, .85); z-index: 999999; display: none;
  pointer-events: none; animation: cdspin .8s linear infinite; }
@keyframes cdspin { to { transform: rotate(360deg); } }
"""

_CD_JS = """
export default function(component) {
  const { parentElement } = component;
  if (parentElement.__cdInit) return;
  parentElement.__cdInit = true;
  const el = parentElement.querySelector('#cd');
  const DURATION = 60000;
  const start = Date.now();
  const tick = () => {
    const elapsed = (Date.now() - start) % DURATION;
    el.textContent = Math.ceil((DURATION - elapsed) / 1000);
  };
  tick();
  setInterval(tick, 250);
  const spin = parentElement.querySelector('#spin');
  let spinShown = false, lastMut = Date.now(), maxTimer = null;
  const showSpin = () => {
    spin.style.display = 'block'; spinShown = true; lastMut = Date.now();
    if (maxTimer) clearTimeout(maxTimer);
    maxTimer = setTimeout(hideSpin, 20000);
  };
  const hideSpin = () => {
    spin.style.display = 'none'; spinShown = false;
    if (maxTimer) { clearTimeout(maxTimer); maxTimer = null; }
  };
  document.addEventListener('click', (e) => {
    if (e.target.closest('[data-testid="stButton"]')) showSpin();
  }, true);
  new MutationObserver((muts) => {
    for (const m of muts) {
      if (parentElement.contains(m.target)) continue;
      lastMut = Date.now();
      if (document.querySelector('.stale-element, [data-stale="true"]')) {
        showSpin();
      }
    }
  }).observe(document.body, {
    subtree: true, childList: true, attributes: true,
    attributeFilter: ['class', 'data-stale'],
  });
  setInterval(() => {
    if (spinShown && Date.now() - lastMut > 800) hideSpin();
  }, 200);
  let ptrY = null;
  window.addEventListener('touchstart', (e) => {
    ptrY = (window.scrollY <= 0) ? e.touches[0].clientY : null;
  }, { passive: true });
  window.addEventListener('touchmove', (e) => {
    if (ptrY === null) return;
    if (e.touches[0].clientY - ptrY > 400) {
      ptrY = null;
      location.reload();
    }
  }, { passive: true });
}
"""

_countdown = st.components.v2.component(
    "sync_countdown", html=_CD_HTML, css=_CD_CSS, js=_CD_JS,
    isolate_styles=False,
)
_countdown()


@st.fragment
def add_section():
    st.markdown("<div class='section-title'>支出を追加</div>", unsafe_allow_html=True)

    epoch = st.session_state.get("amt_epoch", 0)
    amt_key = f"amt_{epoch}"
    _amount_input(data={"value": 0}, default={"value": 0}, key=amt_key,
                  on_value_change=lambda: None)
    spent_on = st.date_input("日付", value=date.today(), key="add_date")
    memo = st.text_input("使い道", key="add_memo")

    def _submit_add():
        epoch_now = st.session_state.get("amt_epoch", 0)
        _state = st.session_state.get(f"amt_{epoch_now}") or {}
        amt = _state.get("value") if isinstance(_state, dict) else _state
        if not amt or amt <= 0:
            st.session_state["add_error"] = True
            return
        d = st.session_state.get("add_date", date.today())
        add_expense(d, int(amt), st.session_state.get("add_memo", ""))
        st.session_state["month"] = d.strftime("%Y-%m")
        st.session_state["amt_epoch"] = epoch_now + 1
        st.session_state["add_memo"] = ""
        st.session_state["add_error"] = False
        st.session_state["add_done"] = True

    st.button("追加する", type="primary", use_container_width=True,
              key="add_submit", on_click=_submit_add)
    if st.session_state.pop("add_error", False):
        st.error("金額を入れてください")
    if st.session_state.pop("add_done", False):
        st.toast("追加しました")
        st.rerun(scope="app")


with st.container(key="sec_add"):
    add_section()


# 今月の一覧 + 編集・削除 (5秒ごとに自動更新)
@st.fragment(run_every=60)
def month_list(month: str):
    df = month_rows(load_all(), month)
    st.markdown("<div class='section-title'>この月の支出</div>",
                unsafe_allow_html=True)
    if not df:
        st.info("この月の支出はまだありません")
        return
    # st.dataframe は pandas を読み込んで起動が遅くなるため HTML テーブルで表示
    rows_html = "".join(
        "<tr>"
        f"<td class='d'>{str(r['spent_on'])[5:].replace('-', '/')}</td>"
        f"<td class='a'>{int(r['amount']):,}</td>"
        f"<td>{html.escape(str(r['memo']))}</td>"
        "</tr>"
        for r in df
    )
    st.markdown(
        f"""
        <div class="exp-table-wrap">
          <table class="exp-table">
            <thead><tr><th>日付</th><th class="a">金額</th><th>使い道</th></tr></thead>
            <tbody>{rows_html}</tbody>
          </table>
        </div>
        """,
        unsafe_allow_html=True,
    )


@st.fragment(run_every=60)
def live_repay(month: str):
    rk_v = repayment_total(month, "くるき")
    ra_v = repayment_total(month, "あかり")
    st.markdown(
        f"""
        <div class="cards">
          <div class="card"><div class="label">くるき</div>
            <div class="value repay">{yen(rk_v)}</div></div>
          <div class="card"><div class="label">あかり</div>
            <div class="value repay">{yen(ra_v)}</div></div>
        </div>
        """,
        unsafe_allow_html=True,
    )


@st.dialog("返済の内訳")
def repay_detail_dialog(target_month: str):
    st.write(f"{target_month} の返済記録")
    for person in ("くるき", "あかり"):
        st.markdown(f"**{person}**")
        entries = load_repayment_entries(target_month, person)
        if entries:
            for e in entries:
                c1, c2 = st.columns([4, 1])
                with c1:
                    line = f"{e['paid_on']} / {yen(int(e['amount']))}"
                    if e["memo"]:
                        line += f" / {e['memo']}"
                    st.write(line)
                with c2:
                    if st.button("削除", key=f"rdel_{e['id']}"):
                        delete_repayment_entry(int(e["id"]))
                        st.rerun()
        else:
            st.caption("記録はまだありません")
        legacy = get_repayment(target_month, person)
        if legacy:
            st.caption(f"旧形式の合計入力分: {yen(legacy)}")
        st.write(f"{person} 合計: {yen(repayment_total(target_month, person))}")


with st.container(key="sec_repay"):
    st.markdown("<div class='section-title'>返済額</div>", unsafe_allow_html=True)
    live_repay(month)
    with st.expander("返済を記録する"):
        st.radio("返済する人", ["くるき", "あかり"], horizontal=True,
                 key="repay_person")
        st.date_input("日付", value=date.today(), key="repay_date")
        st.number_input("金額", min_value=0, step=100, value=None,
                        key="repay_amount")
        st.text_input("内容", key="repay_memo")

        def _submit_repay():
            amt = st.session_state.get("repay_amount")
            if not amt or amt <= 0:
                st.session_state["repay_error"] = True
                return
            d = st.session_state.get("repay_date", date.today())
            add_repayment_entry(
                st.session_state.get("repay_person", "くるき"), d, int(amt),
                st.session_state.get("repay_memo", ""))
            st.session_state["month"] = d.strftime("%Y-%m")
            st.session_state["repay_amount"] = None
            st.session_state["repay_memo"] = ""
            st.session_state["repay_error"] = False
            st.session_state["repay_done"] = True

        st.button("記録する", use_container_width=True, key="repay_add",
                  on_click=_submit_repay)
        if st.session_state.get("repay_error"):
            st.error("金額を入れてください")
    if st.button("詳細", key="repay_detail", use_container_width=True):
        repay_detail_dialog(month)
    if st.session_state.pop("repay_done", False):
        st.toast("返済を記録しました")
        st.rerun()

with st.container(key="sec_list"):
    month_list(month)

    df_month = df
    if df_month:
        with st.expander("支出を編集・削除する"):
            labels = {
                int(r["id"]): f"{r['spent_on']} / {yen(int(r['amount']))}"
                              + (f" / {r['memo']}" if r["memo"] else "")
                for r in df_month
            }
            target_id = st.selectbox("対象を選ぶ", list(labels.keys()),
                                     format_func=lambda i: labels[i])
            row = next(r for r in df_month if int(r["id"]) == int(target_id))
            e_amount = st.number_input(
                "金額", min_value=1, step=100, value=int(row["amount"]),
                key=f"ea_{target_id}",
            )
            e_date = st.date_input(
                "日付",
                value=datetime.strptime(row["spent_on"], "%Y-%m-%d").date(),
                key=f"ed_{target_id}",
            )
            e_memo = st.text_input("使い道", value=row["memo"],
                                   key=f"em_{target_id}")
            if st.button("変更を保存", use_container_width=True, key="edit_save"):
                if e_amount and e_amount > 0:
                    update_expense(target_id, e_date, int(e_amount), e_memo)
                    st.rerun()
            pending_del = st.session_state.get("pending_del")
            if pending_del == int(target_id):
                st.warning(f"この支出 ({labels[int(target_id)]}) を本当に削除しますか？")
                dc1, dc2 = st.columns(2)
                with dc1:
                    if st.button("削除する", use_container_width=True,
                                 key="edit_delete_confirm"):
                        delete_expense(target_id)
                        st.session_state["pending_del"] = None
                        st.rerun()
                with dc2:
                    if st.button("やめる", use_container_width=True,
                                 key="edit_delete_cancel"):
                        st.session_state["pending_del"] = None
                        st.rerun()
            else:
                if st.button("この支出を削除", use_container_width=True,
                             key="edit_delete"):
                    st.session_state["pending_del"] = int(target_id)
                    st.rerun()


@st.fragment(run_every=60)
def live_months():
    df_all_m = load_all()
    months6 = [shift_month(date.today().strftime("%Y-%m"), -i) for i in range(5, -1, -1)]
    totals = {mm: rows_total(month_rows(df_all_m, mm)) for mm in months6}
    max_total = max(totals.values()) if totals else 0
    rows_html = []
    for mm in months6:
        yy, mo = mm.split("-")
        w = (totals[mm] / max_total * 100) if max_total > 0 else 0
        cur = " current" if mm == date.today().strftime("%Y-%m") else ""
        rows_html.append(
            f"<div class='mrow'><div class='mlabel'>{int(mo)}月</div>"
            f"<div class='mbar-wrap'><div class='mbar{cur}' style='width:{w:.1f}%'></div></div>"
            f"<div class='mval'>{yen(totals[mm])}</div></div>"
        )
    st.markdown("".join(rows_html), unsafe_allow_html=True)


with st.container(key="sec_months"):
    st.markdown("<div class='section-title'>月ごとの支出（直近6ヶ月）</div>",
                unsafe_allow_html=True)
    live_months()


with st.expander("バックアップ用データ表示（ミューズの保存用）"):
    if st.button("データを表示する", key="btn_show_backup"):
        st.session_state["backup_shown"] = True
    if st.session_state.get("backup_shown"):
        st.code(build_backup_payload(), language="json")

# 日次スナップショットは表示を邪魔しないよう最後に実行する
maybe_snapshot()
