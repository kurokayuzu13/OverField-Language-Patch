# OverField v0.5 - status paket dan base untuk versi berikutnya

Tanggal: 2026-12-24
Versi: **v0.5** (stabil, sudah diverifikasi di game)

## Base
- Paket: `E:\es kul kul owo\OverField-v0.5` / `-JP` / `-KO`
- `payload.json`: `patch_version` v0.5, 429 bundle, revision 2026-12-04-03-00-00, mode inplace.
- Bahasa: japanese. Jangan rebuild dari v0.2 mentah atau sumber CN pristine -
  rebuild dari CN menghapus terjemahan yang sudah ada.

## Isi
- `bundles/` 429 file, semua terdaftar di `payload.json` (name, file, sha256, size).
- `String/` JSON per tab sheet (48 tab) hasil regen dari master xlsx.
- `sheet/` master `OverField-Translation-Master.xlsx`.

## Catatan font (v0.5)
- Japanese: the per-bundle `LiberationSans SDF` in the menutask UI had no fallback at
  all and no kana glyphs; it now falls back to `2_SourceHanSansSC-Medium SDF 1`
  (dynamic, kana-capable). The 7 kana labels using it render real glyphs.

Audit seluruh bundle: 0 label yang rantai font-nya tidak bisa render bahasanya.
