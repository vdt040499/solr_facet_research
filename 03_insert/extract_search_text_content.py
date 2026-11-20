#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Với mỗi document, lấy phần tử số 2 (index 1 — nội dung văn bản chính của
mention, theo BR-27 của FRD 20-F01) của `search_text` và ghi vào field `content`.

Lý do: `search_text` là mảng nhiều phần tử; phần tử số 1 (index 0) thường
rỗng hoặc là tiêu đề ngắn, phần tử số 3 (index 2) — khi có — là chuỗi JSON
thô kiểu Facebook (`{"ynm_des":"...", "ynm_name":"..."}`), không phải lời
người dùng viết ra. Vì vậy `content` chỉ nhận search_text[1] (giống việc luồng
copy data của app sẽ làm, BR-27 / BR-31). Analyzer của `content` (text_vi_cloud)
tự sinh cụm từ lẫn hashtag (token có dấu #) lúc index để facet word cloud.

`search_text` được GIỮ NGUYÊN (đủ mảng, analyzer text_vi) để kết quả search
khớp tuyệt đối với Solr testing.

Đọc/ghi theo stream (ijson) — không load nguyên file vào RAM, an toàn với
file lớn hơn RAM khả dụng.

Usage: python extract_search_text_content.py <input.json> <output.json> [limit]
"""

import sys
import json
import ijson

# Field nguồn và field đích trong schema topic (FRD 20-F01 S9)
SOURCE_FIELD = 'search_text'
CONTENT_FIELD = 'content'
CONTENT_SOURCE_INDEX = 1  # phần tử số 2 của search_text

if sys.platform == 'win32':
    import io
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8')


def extract(input_file, output_file, limit=None):
    total = 0
    kept_index1 = 0
    empty_or_missing = 0

    with open(input_file, 'rb') as fin, open(output_file, 'w', encoding='utf-8') as fout:
        fout.write('[\n')
        first = True
        for doc in ijson.items(fin, 'item'):
            st = doc.get(SOURCE_FIELD)
            if (isinstance(st, list) and len(st) > CONTENT_SOURCE_INDEX
                    and isinstance(st[CONTENT_SOURCE_INDEX], str) and st[CONTENT_SOURCE_INDEX].strip()):
                doc[CONTENT_FIELD] = [st[CONTENT_SOURCE_INDEX]]
                kept_index1 += 1
            else:
                # Không có phần tử số 2 hợp lệ — vẫn insert bình thường, không báo
                # lỗi (BR-32), chỉ là document không có content để facet.
                empty_or_missing += 1

            if not first:
                fout.write(',\n')
            fout.write(json.dumps(doc, ensure_ascii=False))
            first = False

            total += 1
            if total % 5000 == 0:
                print(f"\r  Đã xử lý {total:,} documents...", end='', flush=True)
            if limit and total >= limit:
                break
        fout.write('\n]\n')

    print()
    print(f"✅ Xong. Tổng: {total:,} | Giữ index[1]: {kept_index1:,} | Không có index[1] hợp lệ: {empty_or_missing:,}")
    print(f"   Output: {output_file}")


if __name__ == "__main__":
    if len(sys.argv) < 3:
        print("Usage: python extract_search_text_content.py <input.json> <output.json> [limit]")
        sys.exit(1)
    input_file = sys.argv[1]
    output_file = sys.argv[2]
    limit = int(sys.argv[3]) if len(sys.argv) > 3 else None
    extract(input_file, output_file, limit)
