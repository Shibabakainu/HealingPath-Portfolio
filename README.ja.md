# HealingPath

[デモを試す](https://healing-path.onrender.com/) · [English](README.md) · [推薦ロジック](docs/recommendation.md) · [API の利用例](docs/api.md)

**その日の気分や体力、移動に使える時間に合わせて、自分のペースで自然に触れられる場所を探す Web アプリです。** 神戸情報大学院大学の修士研究として開発しました。神戸・阪神、大阪、東京の計30か所と、出発地となる13駅に対応しています。

[![HealingPath のトップページ](screenshots/home-ja.png)](https://healing-path.onrender.com/)

## 体験の流れ

「自然を探す」から、アカウントなしで始められます。出発駅を選び、ストレスや疲れの程度、人と過ごしたい気持ちを入力すると、候補地と推薦理由が表示されます。アクセス情報を確認した後、5分・15分・30分の中から過ごす時間の目安を選べます。途中で切り上げることもできます。

| 今の状態を入力 | 現地での過ごし方 | 振り返り |
| --- | --- | --- |
| ![状態入力](screenshots/check-in.png) | ![チェックリスト](screenshots/activity-checklist.png) | ![振り返り](screenshots/reflection.png) |

ユーザー名で登録すると、好みや体験履歴を保存できます。ゲストの振り返りはアカウント用のデータベースには保存しません。神戸の研究用基準経路では、本人の同意に基づきフィードバックを好みの調整に利用できます。出発駅を選んだ場合の体験履歴は別に管理し、この調整には使いません。

## 開発で工夫した点

- **推薦理由を説明できる設計**　緑、水辺、樹木密度、静けさ、開放感の5項目を用いて類似度を計算し、移動時間と難易度を考慮します。[計算例](docs/recommendation.md)では、環境の類似度が高い奥須磨公園より、相楽園が上位に来る理由を示しています。
- **移動時間が取得できない場合の扱い**　出発駅からの所要時間が不明な候補は、環境との相性だけで別に表示します。[実装](healingpath/discovery.py)
- **位置情報と履歴の分離**　現在地を使う操作は本人が選択し、駅を基準にした推薦順位は維持します。ブラウザの履歴を復元する際に GPS 座標を引き継ぎません。[地図](access-map.js)・[画面復元](navigation-state.js)

## ローカルで実行する

Python 3.11 と Git を使います。仮想環境を作成した後、お使いの環境に合わせて有効化してください。標準の起動方法では API キーは不要です。

```sh
git clone https://github.com/Shibabakainu/HealingPath-Portfolio.git
cd HealingPath-Portfolio
python -m venv .venv
```

| Windows PowerShell | macOS / Linux |
| --- | --- |
| `.\.venv\Scripts\Activate.ps1` | `source .venv/bin/activate` |

```sh
python -m pip install -r requirements.txt
python -m scripts.run_local
```

[http://127.0.0.1:8000/](http://127.0.0.1:8000/) を開いてください。初回起動時に専用の SQLite ファイルが `runtime/portfolio.sqlite3` に作成されます。再起動後もデータは保持されます。終了する場合は Ctrl+C を押してください。

外部 API が無効の場合、研究用の基準経路では固定の所要時間を使い、駅を選んだ検索では移動条件が未確認であることを表示します。地図の埋め込み、経路検索、自由記述の解析については[設定とテスト手順](docs/architecture.md)をご覧ください。

## 技術構成と研究の範囲

バックエンドは Python、FastAPI、Pydantic、SQLAlchemy、Alembic、SQLite、フロントエンドは HTML、CSS、JavaScript で構成しています。日本語と英語に対応しています。

環境の評価値と推薦の重みには暫定的なものが含まれます。自動テストは実装の動作を確認するものであり、健康への効果を検証するものではありません。診断や治療を目的としたシステムではありません。公開版には参加者のデータベースやアンケート回答は含まれません。

[画像の出典とライセンス](docs/spot_image_sources.md) · [地点情報の出典](docs/journey_metadata_review.md) · [OpenStreetMap contributors](https://www.openstreetmap.org/copyright)
