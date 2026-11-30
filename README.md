# tochigi-reiki-git

栃木県例規集（[Reiki-Base インターネット版](https://pref.tochigi.g-reiki.net/tochigi/reiki_menu.html)）の条例・規則・告示・訓令等を Markdown 化し、**「内容現在」の更新ごとに Git コミットとして履歴管理**するためのツールです。

[日本の全法令を git の履歴にしてみた（houritsu）](https://zenn.dev/koheiwada/articles/houritsu-japanese-laws-as-git)に着想を得ています。

## 特徴

- **外部依存ゼロ（Python 3.11+ 標準ライブラリのみ）** で動作
- **五十音順目次（`reiki_kana`）** から全件を取得し、公式の種別番号ベース（`laws/jorei/`, `laws/kisoku/`, `laws/kokuji/` 等）で配置（ぎょうせい独自の体系分類には依存しない設計）
- **法令IDベースのファイルパス**（例: `laws/jorei/e101RG00001415.md`）により、題名改正があっても `git log` で追跡可能
- 各ファイルに `as_of_date` を埋め込まない設計のため、例規集の更新時に **実際に改正された例規だけ** が `git diff` に現れる
- 条ごとに Markdown 見出し（`### 第1条(目的)`）を出力するため、`git diff` のハンク見出しや `git log -L` が見やすい
- `verify` コマンドで、キャッシュ HTML からの変換結果が 1 バイト単位で再現一致するか検証可能

## 使い方（WSL / Linux / macOS）

```bash
# 1. リモートの「内容現在」とローカルの状態を確認（HTTP 1リクエストのみ）
PYTHONPATH=src python3 -m tochigi_reiki.cli status

# 2. まずは少数件で動作確認（例: 五十音の「あ」行のみ取得）
PYTHONPATH=src python3 -m tochigi_reiki.cli sync --kana a --delay 1.0

# 3. 全件取得して Git コミットまで実行（初回はリクエスト間隔を空けるため数十分かかります）
PYTHONPATH=src python3 -m tochigi_reiki.cli sync --delay 1.0 --commit

# 4. キャッシュ HTML からネットワークなしで再変換
PYTHONPATH=src python3 -m tochigi_reiki.cli convert

# 5. キャッシュ HTML と laws/ の 1 バイト一致検証
PYTHONPATH=src python3 -m tochigi_reiki.cli verify
```

### 主なオプション

| オプション | 説明 |
| :--- | :--- |
| `--delay <秒>` | HTTP リクエスト間の待機秒数（デフォルト: `1.0`） |
| `--kana a,i` | 指定した五十音ページのみ取得（テスト用） |
| `--limit N` | 取得件数を最大 `N` 件に制限（テスト用） |
| `--use-cache` | `.cache/html/` にキャッシュ済み HTML があれば再利用 |
| `--force` | 「内容現在」が変わっていなくても強制再取得 |
| `--commit` | 取得後に `laws/`, `INDEX.md`, `metadata.json` をステージ＆コミット |
| `--use-current-date` | コミット日時を「内容現在」ではなく現在時刻にする |
| `--include-revise-records` | `(令元条例22・一部改正)` 等の沿革注記も本文に含める（デフォルトは除外） |

## 出力構成

```text
laws/
  jorei/    # 条例
  kisoku/   # 規則
  kunrei/   # 訓令
  kitei/    # 規程
  kokuji/   # 告示
  kokoku/   # 公告
  other/    # その他
INDEX.md      # 収録例規の一覧（制定日順）
metadata.json # 最新の「内容現在」日・件数など
```

## GitHub Actions による自動更新

`.github/workflows/sync.yml` を同梱しています。毎日 9:00（JST）に `reiki_menu.html` の「内容現在」を確認し、更新があった場合のみ全件同期して自動コミット・プッシュします。また、GitHub Actions の 60 日間無活動による自動停止を防ぐため、月 1 回 `last_checked.txt` に最終確認日時を記録して自動コミットします。

## 運用・法務上の注意点

- **過去履歴の扱い**: 栃木県例規集のインターネット版は最新の「内容現在」1時点分のみを公開しているため、本ツールで記録できるのは**初回同期以降の改正履歴**です。
- **サーバー負荷への配慮**: `--delay` を極端に短くせず（推奨 1.0 秒以上）、更新チェックは `status` または通常の `sync`（`内容現在` が同じなら即終了）を使ってください。
- **著作権**: 条例・規則等の本文自体は著作権法第 13 条により著作権の対象外ですが、例規集サイトの編集要素・利用規約に配慮し、再配布・一般公開を行う際は栃木県および配信元の利用条件を確認してください。

## 例規分析 Web アプリ

[栃木県例規分析](https://groovywave.github.io/tochigi-reiki-git/) は、収録例規の全文検索、引用の抽出、依存関係図、Git 履歴の新旧対照表、Microsoft 365 Copilot との手動連携を提供します。検索条件と判断結果の処理はブラウザー内で行います。[操作マニュアル](https://groovywave.github.io/tochigi-reiki-git/guide.html)

### GitHub Pages の初回公開

1. 統合プルリクエストを `main` にマージします。
2. リポジトリの **Settings → Pages → Build and deployment → Source** で **GitHub Actions** を選択します。
3. **Actions → Reiki web → Run workflow** で `main` を選び、実行します。
4. `build` と `deploy` の成功を確認し、上記の公開 URL で基準日と収録件数を確認します。

県例規集の取得は従来の **Sync Tochigi Reikishu** が担当します。そのワークフローが `main` で正常終了すると、更新後のデータから Pages を再構築します。プルリクエストではビルドとテストを実行します。

### 開発・検証

Git 履歴を含むチェックアウトで以下を実行します。生成物は `docs/data/` に作成されます。

```sh
python scripts/build_web.py
PYTHONPATH=src python -m unittest discover -s tests
node --test tests/web.test.mjs
```

Chromium の統合テストは **Reiki web** で実行されます。同じ環境をローカルに用意する場合は Node.js 24、Playwright 1.62.1 とその Chromium を使用し、`node --test tests/browser.test.mjs` を実行します。対応する既存ブラウザーを使う場合は `REIKI_CHROMIUM` に実行ファイルのパスを指定できます。
