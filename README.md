# OverField 日本語パッチ v0.5

中国語版 Windows クライアント **OverField** のためのネイティブ日本語ローカライズです。
パッチはゲームの YooAsset マニフェストが指すパスへバンドルの内容を直接上書きするため、
XUnity・BepInEx・翻訳オーバーレイは不要です。

## v0.5 の変更点

- `payload.json` の `patch_version` を `v0.5` に、バンドル 429 個、リビジョン
  `2026-12-04-03-00-00`。
- 日本語: menutask UI のバンドル内 `LiberationSans SDF` はフォールバックも仮名グリフも
  持っていませんでした。動的フォント `2_SourceHanSansSC-Medium SDF 1` をフォールバックに
  追加し、このフォントを使っていた仮名ラベル 7 個が正しく描画されるようになりました。
- `String/` にシートから再生成したカテゴリ別の翻訳 JSON（48 タブ、155637 行）、
  `sheet/OverField-Translation-Master.xlsx` にマスターワークブックを同梱。
- `payload.json` から外れた孤立バンドルファイルを `bundles/` から削除。

## インプレース導入

`install.py` は、現在のマニフェストが参照している場所（まずフラットな
`StreamingAssets`、次に一致する `__info` を持つ `CacheFiles`）のバンドル内容を
上書きします。マニフェスト本体、`.hash`、バージョン指定子は一切変更しないため、
ランチャーのリソース検証は常に元の三点セットを見ます。

初回の上書き前に、対象ファイル（およびキャッシュの `__info`）は SHA-256 付きで
`PatchBackups\unmodified` に退避されます。`--restore` で元の中国語クライアントに
戻せます。

## 同梱内容

- バンドル 429 個: `bundles/`（`payload.json` に `name` / `file` / `sha256` / `size` で
  列挙）。
- `install.py`（標準ライブラリのみ、Python 3.10 以上）、`install.cmd`、`manifest.py`。
- `String/` のタブ別翻訳 JSON と `sheet/OverField-Translation-Master.xlsx`。

## 対応環境

| 項目 | 対応値 |
| --- | --- |
| プラットフォーム | Windows PC |
| クライアント | 中国語クライアント、プログラムビルド `2026-10-21-14-05-50` |
| YooAsset リビジョン | `2026-12-04-03-00-00`（旧 2026-11-25 も可） |
| マニフェスト形式 | YooAsset `2.0.0` |
| インストーラ | Python 3.10 以上、外部パッケージ不要 |

## 確認とインストール

    python install.py --game "C:\path\to\OverField" --check
    python install.py --game "C:\path\to\OverField" --human --check

`--check` は読み取り専用でファイルを書きません。`--apply` が保護付きのインプレース
書き込みを行い、`--restore <backup dir>` が元のファイルを戻します。

`install.cmd` も同じ流れをラップしています。OverField を終了し、ゲームフォルダを
`install.cmd` にドラッグして、メニュー 1（インストール）/ 2（復元）/ 3（終了）を選びます。
