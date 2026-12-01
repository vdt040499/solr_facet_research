# Flow xử lý của fieldType `text_vi_cloud` (index)

Câu ví dụ (nội dung mention có lẫn HTML):

```html
<p><b>Chúc mừng</b> đội tuyển đã giành chiến thắng, thật tự hào quá!<br>Cảm ơn mọi người &amp; #ViệtNam</p>
```

Ký hiệu: `term@position`. Mỗi bước nhận đầu ra của bước ngay trên. `↵` là ký tự xuống dòng.

| # | Thành phần | Công dụng | Cách hoạt động | Đầu vào | Đầu ra |
|:-:|---|---|---|---|---|
| 0 | `HTMLStripCharFilter` | Làm sạch HTML trước khi tách từ | Xoá thẻ inline (`<b>`). Thẻ khối (`<p>`, `<br>`) thành xuống dòng. Giải mã entity (`&amp;` → `&`) | Câu HTML gốc | `↵Chúc mừng đội tuyển đã giành chiến thắng, thật tự hào quá!↵Cảm ơn mọi người & #ViệtNam↵` |
| 1a | `VietnameseTokenizer`: tìm hashtag | Đánh dấu hashtag để xử lý riêng | Regex: `#` không đứng sau chữ/số, theo sau là chữ/số/`_` | Văn bản bước 0 | Hashtag `#ViệtNam` |
| 1b | `VietnameseTokenizer`: tách luồng chính | Giữ position giống `WhitespaceTokenizer` để search không đổi | Cắt theo khoảng trắng (gồm cả xuống dòng), mỗi token 1 position. Token trùng hashtag thì type `HASHTAG` | Văn bản bước 0 | 18 token: `Chúc@1` `mừng@2` `đội@3` `tuyển@4` `đã@5` `giành@6` `chiến@7` `thắng,@8` `thật@9` `tự@10` `hào@11` `quá!@12` `Cảm@13` `ơn@14` `mọi@15` `người@16` `&@17` `#ViệtNam@18` |
| 1c | `VietnameseTokenizer`: che hashtag | Không cho VnCoreNLP ghép từ xuyên qua hashtag | Ký tự đầu hashtag thành `,`, phần còn lại thành dấu cách (độ dài giữ nguyên) | Văn bản bước 0 | `…↵Cảm ơn mọi người & ,       ↵` |
| 1d | `VietnameseTokenizer`: chuẩn hoá | Đưa văn bản về dạng VnCoreNLP hiểu | Đổi `_` thành dấu cách, áp bảng chuẩn hoá ký tự của VnCoreNLP | Văn bản đã che | Không đổi |
| 1e | `VietnameseTokenizer`: VnCoreNLP tách từ | Nhận ra từ ghép nhiều âm tiết | Mô hình `wseg`, nối âm tiết bằng `_` | Văn bản đã chuẩn hoá | `Chúc_mừng` `đội_tuyển` `đã` `giành` `chiến_thắng` `,` `thật` `tự_hào` `quá` `!` `Cảm_ơn` `mọi` `người` `&` `,` |
| 1f | `VietnameseTokenizer`: gộp cụm (tuỳ chọn) | Ghép cụm VnCoreNLP không nhận ra | Theo file `phrases`; schema hiện tại không bật | Danh sách từ 1e | Không đổi |
| 1g | `VietnameseTokenizer`: định vị từ ghép | Biết từ ghép phủ những token chính nào | Tìm lại vị trí từng âm tiết trong văn bản bước 0 | 5 từ ghép | `Chúc mừng` phủ `Chúc`+`mừng`; `đội tuyển` phủ `đội`+`tuyển`; `chiến thắng` phủ `chiến`+`thắng,`; `tự hào` phủ `tự`+`hào`; `Cảm ơn` phủ `Cảm`+`ơn` |
| 1h | `VietnameseTokenizer`: xếp chồng | Thêm term cụm từ mà không đẩy position | Gắn từ ghép vào token chính đầu tiên nó phủ, `posInc=0`. Chỉ giữ từ phủ ≥ 2 token và chỉ gồm chữ/số | 18 token + 5 từ ghép | `Chúc mừng@1` `đội tuyển@3` `chiến thắng@7` `tự hào@10` `Cảm ơn@13` |
| 1i | `VietnameseTokenizer`: phát token | Đưa kết quả cho filter | Mỗi token chính, theo sau là từ ghép xếp chồng trên nó | 18 token + 5 từ ghép | **23 term**: 18 token của 1b + 5 từ ghép của 1h |
| 2 | `StopFilter` | Loại từ vô nghĩa | So **nguyên term** với `stopwords.txt`. Trùng thì xoá, position để trống. `quá!`, `thắng,` dính dấu nên được giữ | 23 term | **22 term**: xoá `đã@5` |
| 3 | `WordDelimiterGraphFilter` | Query khớp cả `quá` lẫn `quá!`, có `ViệtNam` bên cạnh `#ViệtNam` | Token có ký tự phân cách: giữ gốc, thêm bản nối các phần chữ. Dấu cách coi là chữ nên từ ghép không bị đụng. Token toàn ký hiệu (`&`) giữ nguyên | 22 term | **25 term**: thêm `thắng@8`, `quá@12`, `ViệtNam@18` |
| 4 | `LowerCaseFilter` | Gộp biến thể hoa/thường cho facet | Hạ chữ thường, không bỏ dấu | 25 term | **25 term index**: `chúc` `chúc mừng` `mừng` `đội` `đội tuyển` `tuyển` `giành` `chiến` `chiến thắng` `thắng,` `thắng` `thật` `tự` `tự hào` `hào` `quá!` `quá` `cảm` `cảm ơn` `ơn` `mọi` `người` `&` `#việtnam` `việtnam` |
