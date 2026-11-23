# So sánh query: `text_vi_exactly` vs `text_vi_cloud`

- **Ngày test:** 2026-11-23
- **Solr:** container `solr_9_libtest` (port 8984), core `topic_140975`
- **Field:** `search_text_exactly` (`text_vi_exactly`) và `search_text_exactly_cloud` (`text_vi_cloud`)
- **Mention test:** `016cb3f5-5366-5696-a0d4-e9bc9c7cabc5`, phần tử dài nhất của `search_text`
- **Cách test:** index tạm 1 doc (`id=zz_tmp_analyze_compare`) có giá trị như nhau ở cả 2 field. Chạy từng query với `fq=id:zz_tmp_analyze_compare`, so `numFound`, sau đó xoá doc tạm.

## Nội dung mention

```
🐿 ️ anh ơi chữ đẹp không có chung tình đâu 🐿 ️ đúng rồi ,đúng rồi ,chuẩn cơm mẹ nấu , tự hào quá
(vì Alex viết được chữ anh Sơn.K) 🐷 em cũng viết được chữ Sơn.K á 🐿 ️ thôi em ơi anh hông cần đâu
*nũng nịu * 🧎‍♀ ️ 🧎‍♀ ️ 🧎‍♀ ️ giọng nũng nịu kìa trời #sonk #lehongson #TinhHaSayHi #viral
```

## Kết quả

**Tổng:** 28 query, **18 khớp**, **10 lệch**.

| # | Query | `_exactly` | `_cloud` | Kết quả | Nguyên nhân |
|--:|---|:-:|:-:|:-:|---|
| 1 | `"chung tình"` | 1 | 0 | ❌ | Âm tiết từ ghép cùng position |
| 2 | `"tự hào"` | 1 | 0 | ❌ | Âm tiết từ ghép cùng position |
| 3 | `"tự hào quá"` | 1 | 0 | ❌ | Âm tiết từ ghép cùng position |
| 4 | `"nấu tự hào"` | 0 | 0 | ✅ | (có `,` ở giữa, cả hai đều không khớp) |
| 5 | `"nũng nịu"` | 1 | 0 | ❌ | Âm tiết từ ghép cùng position |
| 6 | `"giọng nũng nịu kìa"` | 1 | 0 | ❌ | Âm tiết từ ghép cùng position |
| 7 | `"chuẩn cơm mẹ nấu"` | 1 | 1 | ✅ | |
| 8 | `"đúng rồi"` | 1 | 1 | ✅ | |
| 9 | `"anh ơi chữ đẹp"` | 1 | 1 | ✅ | |
| 10 | `"chữ đẹp không có chung tình"` | 1 | 0 | ❌ | Âm tiết từ ghép cùng position |
| 11 | `tình` | 1 | 1 | ✅ | |
| 12 | `hào` | 1 | 1 | ✅ | |
| 13 | `vì` | 0 | 0 | ✅ | Stopword, query rỗng |
| 14 | `"(vì"` | 1 | 0 | ❌ | Cloud tách `(` + `vì`, `vì` bị StopFilter xoá |
| 15 | `"sơn.k"` | 1 | 1 | ✅ | |
| 16 | `"sơn.k)"` | 1 | 1 | ✅ | |
| 17 | `sonk` | 1 | 1 | ✅ | |
| 18 | `"#viral"` | 1 | 1 | ✅ | |
| 19 | `viral` | 1 | 1 | ✅ | |
| 20 | `"#tinhhasayhi"` | 1 | 1 | ✅ | |
| 21 | `"chungtình"` | 0 | 1 | ❌ | Cloud sinh thêm dạng nối (WDGF `catenateAll`) |
| 22 | `"chung tình đâu"` | 1 | 0 | ❌ | Âm tiết từ ghép cùng position |
| 23 | `"viết được chữ"` | 1 | 1 | ✅ | |
| 24 | `"đúng rồi đúng"` | 1 | 0 | ❌ | Dấu câu dính chữ (`,đúng`) thêm 1 position |
| 25 | `"đâu nũng"` | 1 | 0 | ❌ | Dấu câu dính chữ (`*nũng`) thêm 1 position |
| 26 | `"rồi chuẩn cơm"` | 1 | 1 | ✅ | |
| 27 | `"anh sơn.k"` | 1 | 1 | ✅ | |
| 28 | `"quá alex"` | 0 | 0 | ✅ | (có `(vì` ở giữa) |

## Khác biệt term khi index

| Chỉ có ở `_exactly` | Chỉ có ở `_cloud` |
|---|---|
| `(vì`, `*nũng`, `,chuẩn`, `,đúng`, `sơn.k)`, `vì` | `(`, `)`, `chung tình`, `chungtình`, `nũng nịu`, `nũngnịu`, `tự hào`, `tựhào` |

## So sánh position

```
exactly : chung@9   tình@10                      → "chung tình" khớp
cloud   : chung tình@9  chung@9  tình@9          → "chung tình" không khớp (cần tình@10)

exactly : đâu@49  *nũng@50 / nũng@50             → "đâu nũng" khớp
cloud   : đâu@51  *@52  nũng nịu@53 / nũng@53    → "đâu nũng" không khớp
```

## Nguyên nhân gốc

1. **Âm tiết từ ghép cùng position.** `VietnameseTokenizer` phát từ ghép (`chung tình`) thành 1 token với `posInc=1`. `PatternCaptureGroupFilter` tách ra âm tiết nhưng đặt chúng cùng position với token gốc (`posInc=0`). Phrase query chạy qua bên trong từ ghép vì thế bị trượt.
2. **Hai bên tách dấu câu khác nhau.** WhitespaceTokenizer giữ `,đúng` thành 1 token. VnCoreNLP tách thành `,` + `đúng`, nên position bị dịch thêm 1 cho mỗi dấu câu dính chữ.

## Hướng xử lý

- **A (khuyến nghị):** search trên `search_text_exactly`, facet trên `search_text_exactly_cloud`. Cần thêm `<copyField source="search_text" dest="search_text_exactly_cloud"/>`, vì lúc test field cloud đang rỗng (0/79.000 doc).
- **B:** sửa `VietnameseTokenizer`: giữ luồng token giống WhitespaceTokenizer, chỉ chèn thêm token từ ghép (`posInc=0`, `positionLength=N`). Sau đó thêm `FlattenGraphFilterFactory` và bỏ `PatternCaptureGroupFilter`.

## Sau khi sửa (hướng B), ngày 2026-11-23

Đã chọn hướng B. Không dùng `FlattenGraphFilter`: luồng chính đã tự giữ đúng position, và `_exactly` cũng không dùng filter này.

**Thay đổi**
- `VietnameseTokenizer`: luồng chính tách token giống hệt `WhitespaceTokenizer`. Từ ghép VnCoreNLP được xếp chồng lên với `posInc=0`, `positionLength=N`, chỉ khi nó phủ từ 2 token trở lên và chỉ gồm chữ/số + dấu cách. Hashtag được che bằng `,` để VnCoreNLP không ghép từ xuyên qua hashtag.
- `text_vi_cloud`: bỏ `PatternCaptureGroupFilter`, chuỗi filter giống `text_vi_exactly`. WDGF dùng `types="wdfftypes_cloud.txt"` (dấu cách = ALPHA) để không sinh `chungtình`.
- Thêm copyField `search_text` → `search_text_exactly_cloud`.

**Kết quả**

| Test | Kết quả |
|---|---|
| 28 query trên mention `016cb3f5…` | 28/28 khớp (trước đây 18/28) |
| Parity (term, position), 1000 doc, seed 1234 | 987/987 giá trị khớp |
| Parity (term, position), 3000 doc, seed 98765 | 2972/2972 giá trị khớp |
| `numFound` trên index thật (87.287 doc), 186 query (150 từ ghép top facet + 30 hashtag + 6 query khác) | 186/186 khớp |
| Số doc có field | `_exactly` 87.073 = `_cloud` 87.073 |

Chạy lại parity: `python 04_test/test_cloud_parity.py --sample 1000 --workers 16`

**Facet word cloud (top 10):** tinh hà say hi 6611, quang hùng masterd 5124, quán quân 3822, chúc mừng 3776, cảm ơn 2894, anh trai 2857, hành trình 2449, chung kết 2317, tự hào 2058, chương trình 2007.

**Facet hashtag (top 5):** #tinhhasayhi 22773, #quanghungmasterd 5702, #captainboy 2778, #xuhuong 2363, #quanghungmasterdtinhhasayhi 2231.
