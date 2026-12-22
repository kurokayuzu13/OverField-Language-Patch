# String (Korean)

Satu JSON per kategori sheet, diambil dari OverField-Translation-Master-MTL.xlsx
(kolom Korean). Format tiap file:

    {"tab": "Quest", "language": "Korean", "count": N,
     "rows": [{"key": "...", "bundle": "...", "cn": "...", "text": "..."}]}

- `key`    : alamat slot di tabel game (S|table|id|slot)
- `bundle` : nama tabel sumber
- `cn`     : teks Cina asli
- `text`   : teks Korean
