# String (Japanese)

Satu JSON per kategori sheet, diambil dari OverField-Translation-Master-MTL.xlsx
(kolom Japanese). Format tiap file:

    {"tab": "Quest", "language": "Japanese", "count": N,
     "rows": [{"key": "...", "bundle": "...", "cn": "...", "text": "..."}]}

- `key`    : alamat slot di tabel game (S|table|id|slot)
- `bundle` : nama tabel sumber
- `cn`     : teks Cina asli
- `text`   : teks Japanese
