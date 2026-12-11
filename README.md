# Cuefino 紹介サイト

S0miroが開発する、ゆっくりMovieMaker4向け非公式プラグインシリーズの静的サイトです。GitHub Pagesは `main` のルートを `/cuefino/` に配信します。

## 製品情報を更新する

- `content/products.json` で製品概要、機能ID・検証状態、対応環境、関連製品、提供状況を管理します。各機能の状態は `development`（開発中）、`candidate`（検証中）、`verified`（確認済み）です。
- `offers.beta` と `offers.paid` を個別に設定します。状態は `development`、`preparing`、`live`、`paused` です。併売時は両方を `live` にします。提供範囲は機能IDのリストで指定します。未確定の価格（円）、公開日（YYYY-MM-DD）、提供範囲には `null` を使います。
- `content/updates.json` に、公開承認済みの更新だけを日付、対象製品IDのリスト、タイトル、概要で追加します。
- 製品詳細・更新履歴のページ構造は `tools/templates/` で編集します。トップ、比較、ガイド、FAQでは `BEGIN GENERATED` と `END GENERATED` の間を生成し、その外の本文は手書きで管理します。

リポジトリのルートで実行します。Python 3.9以降の標準ライブラリを使用します。

```sh
python3 tools/render_site.py
python3 tools/render_site.py --check
python3 -B -m unittest discover -s tests
```

生成元と生成済みHTML・sitemapを同じ差分でレビューします。公開ページを追加する場合はcanonicalとsitemapも確認してください。`feedback/` はnoindexのためsitemapに含めません。

## BOOTHへの接続と公開前の確認

`live` の版には、承認済みの公開商品URLと提供範囲が必要です。URLには `https://booth.pm/ja/items/<商品番号>` または `https://<ショップ名>.booth.pm/items/<商品番号>` の形式を使います。ほかの状態では `booth_url` を `null` にすると案内だけが表示されます。

1. 所有者が公開を承認した商品ページをログアウト状態で開き、対象製品・版・価格・公開状態を確認します。生成時のURL検証はURL形式を確認します。
2. JSONを更新して生成し、トップ、比較、製品詳細、ガイド、FAQの提供状態を照合します。商品リンクが提供中の版だけに表示されることをJavaScript無効時にも確認します。
3. 公開差分にプラグイン本体、内部資料、未公開配布情報、認証情報が含まれていないことを確認します。所有者の承認後に公開します。

## ローカルプレビュー

リポジトリを `cuefino` という名前で配置し、その親ディレクトリを配信ルートにします。ブラウザで `http://127.0.0.1:3000/cuefino/` を開きます。

```sh
python3 -m http.server 3000 --bind 127.0.0.1
```

`preregister/` の受付先、同意文・同意版、解除手順を維持してください。テスト時は受付先への通信をモックします。`feedback/` では内容を確認して利用者のメールアプリに引き渡します。旧アンカーの対応は `site-navigation.js` にあります。
