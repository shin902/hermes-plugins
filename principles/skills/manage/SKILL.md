---
name: manage
description: "Use when adding or pruning principles. Keep the index thin."
---

# プリンシプルの運用

プリンシプルは、選択肢がぶつかったときの判断基準である。手順はスキルに、決まったことの記録は Project Memory の decisions に置き、ここには入れない。

## 置き場所

正本は personal-context の Project Memory ルート（`<projects>` = `personal-context/projects`、パスは `<Hermes ルート>/plugin-config/principles/config.json` の `projects_root`）に置く。git 管理しないので、commit は不要。

| 範囲 | 置き場所 |
|---|---|
| 共通 | `<projects>/principles/PRINCIPLES.md` と、同じフォルダの本文 |
| プロジェクト | `<projects>/<name>/principles/PRINCIPLES.md` と、同じフォルダの本文 |

- 作業ディレクトリへのリンク（シンボリックリンク）は張らない。プラグインが正本を直接読む。
- 新しいセッションの開始時に、プラグイン `principles` が共通の索引と、cwd に対応するプロジェクトの索引を注入する。編集は次のセッションから反映される。
- cwd からプロジェクトを決める順番: `<name>/memory/project.md` の `- Repository: <絶対パス>` 行で cwd を含む最長のもの、次に cwd が `<projects>/<name>` の中にある場合、最後に cwd のフォルダ名が `<name>` と一致する場合。プロジェクトの原則が注入されないときは、まず Repository 行を確かめる。
- 注入された内容はクラウドのモデルに送られる。秘密情報や local グループの情報は書かない。

## 形

- `PRINCIPLES.md` はリンク集で、1行に1つ `- [原則の要旨](<カテゴリ>/<slug>.md): 使う場面` と書く（リンクは `PRINCIPLES.md` からの相対パス）。本文は書かない。注入の上限は1スコープ 1,700 字で、超えた分は省略される。
- 末尾の「## スキル」欄には、そのスコープの作業前に読む運用スキルを1行ずつ書く。
- 本文は `principles/<カテゴリ>/<slug>.md` に置く。

```markdown
---
title: 原則の要旨（1文）
when: 使う場面
evidence:
  - 指摘のあったセッションへのリンクや、ユーザーの発言の要約（1件1行）
---
## 基準
するべきこと・しないこと。
## 理由
1〜3文。
## 例
- する: …
- しない: …
```

## 追加する条件

1. ユーザーに複数回指摘されたことだけを書く。`evidence` に2件以上を並べる。
2. 例外: ユーザーが「プリンシプルとして」と明示したときは、1回でも書く。その発言を `evidence` に入れる。
3. 判断を質問してユーザーが答えたときは、その場で原則案を1本示す。書くのは OK をもらってから。
4. 自分の提案や推測を原則にしない。

## 太らせない

1. 追加の前に同じカテゴリの本文を読む。既存の原則に含められるなら、新しいファイルを作らずに `evidence` と例を足す。
2. 複数の原則を1つの抽象的な基準にまとめられるなら統合する。統合した側の `evidence` はすべて引き継ぎ、古いファイルは削除してリンクを1本にする。
3. `PRINCIPLES.md` の1カテゴリが5行を超えたら、カテゴリのリンク集 `principles/<カテゴリ>.md` を作って行を移す。`PRINCIPLES.md` にはそのリンク集へのリンクを1行だけ残す（例: `design.md` がデザイン関連のリンクをまとめ、本文は `design/` に置く）。
4. 廃止するときは本文を `principles/retired/` へ移し、リンクを消す。git 管理していないので、削除すると戻せない。

## 整理

読み取り回数・注入回数・初めて見つかった日時・更新日時・更新回数は、`<Hermes ルート>/plugin-data/principles/usage.json` にプラグインが自動で記録する。整理するときは次を実行する（サンドボックスでは `HOME` がホストと違うので、`HERMES_HOME` を明示する）。

```bash
HERMES_HOME=<Hermes ルート> python3 -I <Hermes ルート>/plugins/principles/report.py
```

レポートには、共通と全プロジェクトについて、上限を超えた `PRINCIPLES.md`、リンク集から辿れないファイル、リンク切れ、30日以上読まれていない原則が出る。統合や廃止はユーザーに一覧で示し、OK をもらってから行う。

読み取りとして数えるのは、`read_file`・`terminal`・`execute_code` に原則ファイルの絶対パスが出てきた回である。注入されるリンクは絶対パスに書き換えてあるので、そのまま開けば数えられる。
