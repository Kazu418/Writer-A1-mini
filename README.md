# Writer A1 mini

友人のノートを、所有者の **Bambu Lab A1 mini + ペンホルダー** で書けるファイルへ変換し、プレビュー承認後に渡すための公開プロジェクトです。変換器の内部名とCLI名は **PlotNote** です。

友人はノートをAgentへ渡し、A4の枚数・片面/両面・文字サイズなどを答えます。Agentが原稿を組み、**実際の筆記軌跡のPDF** を見せます。友人がOKした同じ版のPDFと印刷用ファイルをZIPへまとめ、所有者へ渡します。友人側ではプリンターへ接続しません。

## 入口

| したいこと | 読むもの |
|---|---|
| Agentにノートを作らせる | [AGENTS.md](AGENTS.md) → [友人側の手順](docs/FRIEND_WORKFLOW.md) |
| 固定の機械条件を確認する | [A1 miniの制約](docs/MACHINE_CONSTRAINTS.md) |
| ファイルを受け取り実機で書く | [所有者側の操作](docs/OWNER_OPERATIONS.md) |
| 以前つまずいた点を知る | [実機・データ作成の教訓](docs/PRINTING_LESSONS.md) |
| ソース・字庫・原稿・履歴を探す | [ファイル案内](docs/FILE_MAP.md) |

## 最初に動かす

Python 3.11以降を用意し、リポジトリのルートで実行します。

```sh
sh scripts/bootstrap.sh
.venv/bin/python scripts/prepare_handoff.py prepare \
  --request examples/handoff/request.json \
  --output jobs/example-note
.venv/bin/python scripts/prepare_handoff.py verify jobs/example-note
```

これは小さな同梱サンプルから、A4片面・2タイルの生成と検証を試す例です。`jobs/example-note/preview.pdf` を開いてください。サンプルは全文ノートや筆跡の品質見本ではありません。

納品用の生成・確認・承認・ZIP作成は [FRIEND_WORKFLOW.md](docs/FRIEND_WORKFLOW.md) の順序で行います。本人によるプレビュー承認前に、`approve` を実行しないでください。

```sh
# 本人がプレビューを確認した後だけ実行
.venv/bin/python scripts/prepare_handoff.py approve jobs/example-note \
  --reviewer '本人の名前' \
  --preview-sha256 <確認したPDFのSHA-256>
.venv/bin/python scripts/prepare_handoff.py bundle jobs/example-note \
  --output deliveries/example-note.zip
```

## ストローク字庫を使う

公開字庫には Tomoe と Handwritten Stroke LOD 由来の **3,009種類・3,145字形**を収録しています。複数の字形がある文字は、同じ字形が続かないように選びます。選び方はシードで再現できます。標準中心線で補った文字は、変換結果の `font_usage.standard` に文字別の件数が出ます。

```sh
./plotnote convert examples/japanese-note.pdf \
  --stroke-library src/plotnote/data/writer-strokes.json.gz \
  --stroke-seed 12600 -o jobs/input-preview
```

文字を抽出できるPDFは、元のページ配置を保ちながら筆記ストロークに変換できます。本文では字間・文字サイズ・行頭・上下位置をわずかに変えます。同じ段落内に続きの行と空きがある場合は、行を増やさずに折り返し位置を調整します。本文の行頭にある小さな円形の箇条書きマーカーも筆記ストロークに変換します。回路図や数式では元の整列を優先します。

```sh
.venv/bin/python scripts/render_stroke_document.py \
  input.pdf src/plotnote/data/writer-strokes.json.gz jobs/stroke-preview
```

`stroke-preview.pdf` が筆記軌跡のプレビューです。`font-usage.json` には字形の出典、標準字形で補った箇所、A1 miniの固定描画窓から外れる文字数が出ます。実機用の納品に進むときは、各面を所定の2タイルに配置し、[固定の納品手順](docs/FRIEND_WORKFLOW.md)でG-codeと実寸プレビューを検証してください。

公開字庫の帰属と変換内容は [第三者素材の表示](THIRD_PARTY_NOTICES.md) を参照してください。

## 実機の制約と確認状況

A4の各面を2回、両面なら計4回に分け、毎回紙を所定の端へ合わせます。ペンがノズルより手前にあるため、A4上部には届かない余白があります。描画窓、オフセット、Z、速度、紙の置き方をまとめた [MACHINE_CONSTRAINTS.md](docs/MACHINE_CONSTRAINTS.md) が固定設定の正本です。

所有者がタイル1の筆記完了と良好な結果を確認しました。その後、訂正後のタイル2を開始した記録があります。すべての面の完成や、許可矩形全体の干渉なしまで検証済みという意味ではありません。

本番G-codeは加熱OFFの指定のみですが、本体側で開始時に約75℃、一時停止時に約90℃の目標が設定された実例があります。キャンセル後にホーム状態を失ったこともあります。ペンを外してホームし、最新の全軸ホーム状態を検査してから開始します。取り付け基準、筆圧、停止/再開の注意は [OWNER_OPERATIONS.md](docs/OWNER_OPERATIONS.md) を参照してください。

## ファイルと検証

納品には実寸プレビュー、タイルSVG、G-code、同じG-codeの `.gcode.3mf`、有効プロファイル、マニフェスト、承認記録を含めます。コンテナは再スライス用の3Dモデルではありません。

固定装置用の検証器は、紙予算、各面の2タイル、機械プロファイル、筆記G-code、収容G-code、実際の量子化座標から作ったPDF、チェックサム、承認した版との一致を検査します。ノートの意味、文字の可読性、公式を空白にする対象が適切かは、Agentの原本照合と本人の確認が必要です。

```sh
.venv/bin/python -m pytest -q
```

公開字庫の利用に、旧アーカイブの復元は不要です。入力原本、筆記収集データ、接続情報は手元で管理してください。

## ライセンス

コードは既存の **AGPL-3.0-or-later** を維持します。リポジトリの公開に伴うライセンスの変更はありません。KanjiVG由来の軌跡はCC BY-SA 3.0、Hershey関連データなどの条件は [THIRD_PARTY.md](docs/THIRD_PARTY.md) を参照してください。PyMuPDFはAGPL/商用デュアルライセンスです。個人のノート・筆跡や収録データセットはコードと別の権利を持つため、所有者の許可なく再配布しないでください。
