# OverField v0.5 - status paket dan base untuk versi berikutnya

Tanggal: 2026-12-24
Versi: **v0.5** (stabil, sudah diverifikasi di game)

## Base
- Paket: `E:\es kul kul owo\OverField-v0.5` / `-JP` / `-KO`
- `payload.json`: `patch_version` v0.5, 430 bundle, revision 2026-12-04-03-00-00, mode inplace.
- Bahasa: korean. Jangan rebuild dari v0.2 mentah atau sumber CN pristine -
  rebuild dari CN menghapus terjemahan yang sudah ada.

## Isi
- `bundles/` 430 file, semua terdaftar di `payload.json` (name, file, sha256, size).
- `String/` JSON per tab sheet (48 tab) hasil regen dari master xlsx.
- `sheet/` master `OverField-Translation-Master.xlsx`.

## Catatan font (v0.5)
- Korean: `思源宋体-Heavy SDF` (path_id -7864031068147384616, 419 static chars, 0
  Hangul) and the per-bundle `LiberationSans SDF` in the menutask UI got a
  Hangul-capable fallback (`2_SourceHanSansSC-Medium SDF 1`, dynamic, all 11172
  Hangul syllables in the source TTF). 562 Korean labels that drew empty boxes now
  render real glyphs; audit over all bundles: 0 labels left without a usable glyph.

Audit seluruh bundle: 0 label yang rantai font-nya tidak bisa render bahasanya.
