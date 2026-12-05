# ふたり家計簿

くるき & あかり の2人共有・シンプル家計簿 (Streamlit)

## 機能
- 月ごとに予算を1つ設定 → 使った分だけ残りが減る
- 支出の追加・編集・削除 (日付 / 金額 / カテゴリ / 払った人 / メモ)
- 払った人別・カテゴリ別の合計、予算の使用率バー
- 10秒ごとに自動更新 (相手が追加すると自分の画面にも反映)
- 収入・割り勘精算はなし

## ローカルで動かす
```bash
pip install -r requirements.txt
streamlit run app.py
```

## 公開する (Streamlit Community Cloud)
1. このリポジトリを GitHub に置く
2. https://share.streamlit.io/ で GitHub と連携し、このリポジトリ / `app.py` を選んで Deploy
3. 発行された URL を2人で開く (iPhone の Safari → 共有 →「ホーム画面に追加」が便利)

### データを消えないようにする (推奨)
Streamlit Cloud は再起動でサーバー上のファイルが消えることがあるため、
長期運用では無料の PostgreSQL (Neon など) を用意し、Streamlit Cloud の
Secrets に以下を入れると、そちらに保存される。

```toml
DATABASE_URL = "postgresql://user:password@host/dbname"
# 任意: 2人だけが開ける共通パスワード
APP_PASSWORD = "任意のパスワード"
```

DATABASE_URL が無い場合はサーバー上の SQLite (`data/kakeibo.db`) に保存される。
