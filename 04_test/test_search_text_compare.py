#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
So sánh tính năng search text giữa Solr local (config mới) và Solr testing.

Yêu cầu: kết quả search trên `search_text` của local phải KHỚP CHÍNH XÁC với testing
(cùng số lượng, cùng tập id), trong khi local có thêm field `content`
(type text_vi_cloud) để facet word cloud và hashtag.

Các nhóm kiểm tra:
  1. SchemaParityTests     - `search_text` cùng type và cùng định nghĩa analyzer ở hai môi trường.
  2. SearchParityTests     - mỗi query trong CASES trả cùng số lượng và cùng tập id.
  3. LocalFacetTests       - facet `content` ở local: cụm từ và hashtag (testing chưa có field này).

Cấu hình qua biến môi trường (không hardcode thông tin đăng nhập):
  SOLR_LOCAL_URL        mặc định http://localhost:8984/solr/topic_140975
  SOLR_TESTING_URL      mặc định http://solrtopic-testing.ynm.local/solr/topic_140975
  SOLR_TESTING_USER     bắt buộc để chạy phần so sánh với testing
  SOLR_TESTING_PASSWORD bắt buộc để chạy phần so sánh với testing

Chạy:  python 04_test/test_search_text_compare.py            (chạy test)
       python 04_test/test_search_text_compare.py --report   (in bảng so sánh)
"""

import os
import re
import sys
import unicodedata
import unittest
from dataclasses import dataclass
from typing import Dict, List, Optional, Set, Tuple

import requests

# ---------------------------------------------------------------------------
# Cấu hình
# ---------------------------------------------------------------------------
LOCAL_URL = os.environ.get("SOLR_LOCAL_URL", "http://localhost:8984/solr/topic_140975")
TESTING_URL = os.environ.get("SOLR_TESTING_URL", "http://solrtopic-testing.ynm.local/solr/topic_140975")
TESTING_USER = os.environ.get("SOLR_TESTING_USER")
TESTING_PASSWORD = os.environ.get("SOLR_TESTING_PASSWORD")

SEARCH_HANDLER = "/select"
ID_FIELD = "id"
SEARCH_FIELD = "search_text"
SEARCH_FIELD_TYPE = "text_vi"       # type bắt buộc của search_text ở cả hai môi trường
CONTENT_FIELD = "content"
CONTENT_FIELD_TYPE = "text_vi_cloud"
REQUEST_TIMEOUT_SECONDS = 120
ID_PAGE_SIZE = 5000                 # số id mỗi trang khi quét bằng cursorMark
MAX_IDS_COMPARED = 30000            # vượt ngưỡng này chỉ so số lượng, không so từng id
FACET_LIMIT = 200                   # số bucket lấy khi kiểm tra facet
PHRASE_FACET_MATCHES = r".*\s.*"    # token có dấu cách = cụm từ nhiều tiếng
HASHTAG_FACET_PREFIX = "#"
PHRASE_MIN_RECALL = 0.95            # facet cụm từ phải đếm được >= 95% document thật sự chứa cụm
HASHTAG_MIN_RECALL = 0.99           # hashtag là token nguyên nên phải gần như tuyệt đối


@dataclass(frozen=True)
class Case:
    """Một case search: tên và query Solr; kết quả hai môi trường phải giống hệt nhau."""
    name: str
    q: str


CASES: List[Case] = [
    Case("single_word_dep", "search_text:đẹp"),
    Case("single_word_ban", "search_text:bạn"),
    Case("single_syllable_mung", "search_text:mừng"),
    Case("stopword_va", "search_text:và"),
    Case("phrase_chuc_mung", 'search_text:"chúc mừng"'),
    Case("phrase_ha_noi", 'search_text:"hà nội"'),
    Case("phrase_quan_quan", 'search_text:"quán quân"'),
    Case("phrase_dep_trai", 'search_text:"đẹp trai"'),
    Case("phrase_three_words", 'search_text:"quang hùng masterd"'),
    Case("phrase_upper_case", 'search_text:"CHÚC MỪNG"'),
    Case("unaccented_phrase", 'search_text:"ha noi"'),
    Case("unaccented_word", "search_text:dep"),
    Case("hashtag_quoted", 'search_text:"#tinhhasayhi"'),
    Case("hashtag_plain_term", "search_text:tinhhasayhi"),
    Case("boolean_and", "search_text:đẹp AND search_text:bạn"),
    Case("boolean_or_not", "search_text:(đẹp OR xinh) NOT search_text:bạn"),
    Case("exact_field_ha_noi", 'search_text_exactly:"hà nội"'),
    Case("unknown_term", "search_text:zzzxqjvk"),
]


# ---------------------------------------------------------------------------
# Truy cập Solr
# ---------------------------------------------------------------------------
class SolrClient:
    """Client tối giản cho một core Solr, hỗ trợ basic auth tuỳ chọn."""

    def __init__(self, url: str, user: Optional[str] = None, password: Optional[str] = None):
        self.url = url.rstrip("/")
        self.auth = (user, password) if user else None

    def _post(self, path: str, params: dict) -> dict:
        # POST (form-encoded) để không vướng giới hạn độ dài URL khi query dài
        response = requests.post(self.url + path, data={**params, "wt": "json"}, auth=self.auth,
                                 timeout=REQUEST_TIMEOUT_SECONDS)
        response.raise_for_status()
        return response.json()

    def select(self, **params) -> dict:
        return self._post(SEARCH_HANDLER, params)

    def field_type(self, field: str) -> str:
        data = requests.get(f"{self.url}/schema/fields/{field}", params={"wt": "json"}, auth=self.auth,
                            timeout=REQUEST_TIMEOUT_SECONDS).json()
        return data["field"]["type"]

    def field_type_definition(self, type_name: str) -> dict:
        data = requests.get(f"{self.url}/schema/fieldtypes/{type_name}", params={"wt": "json"}, auth=self.auth,
                            timeout=REQUEST_TIMEOUT_SECONDS).json()
        return data["fieldType"]

    def count(self, q: str) -> int:
        return self.select(q=q, rows=0)["response"]["numFound"]

    def all_ids(self, q: str) -> Optional[Set[str]]:
        """Lấy toàn bộ id khớp query bằng cursorMark; None nếu vượt MAX_IDS_COMPARED (khi đó chỉ so số lượng)."""
        if self.count(q) > MAX_IDS_COMPARED:
            return None
        return {doc[ID_FIELD] for doc in self.scan(q, ID_FIELD)}

    def scan(self, q: str, fl: str):
        """Duyệt mọi document khớp query bằng cursorMark."""
        cursor = "*"
        while True:
            data = self.select(q=q, rows=ID_PAGE_SIZE, fl=fl, sort=f"{ID_FIELD} asc", cursorMark=cursor)
            yield from data["response"]["docs"]
            if data["nextCursorMark"] == cursor:
                return
            cursor = data["nextCursorMark"]

    def facet(self, field: str, **extra) -> Dict[str, int]:
        """Facet một field, trả về {term: số document}."""
        params = {"q": "*:*", "rows": 0, "facet": "true", "facet.field": field, "facet.sort": "count",
                  "facet.mincount": 1, "facet.limit": FACET_LIMIT, **extra}
        flat = self.select(**params)["facet_counts"]["facet_fields"][field]
        return {flat[i]: flat[i + 1] for i in range(0, len(flat), 2)}


def normalize_text(value) -> str:
    text = " ".join(value) if isinstance(value, list) else (value or "")
    return unicodedata.normalize("NFC", text)


def whole_word_pattern(term: str) -> "re.Pattern":
    """Regex khớp nguyên từ/cụm (không dính chữ phía trước và sau), khoảng trắng trong cụm khớp mọi dấu cách."""
    body = re.escape(unicodedata.normalize("NFC", term).casefold()).replace(r"\ ", r"\s+")
    return re.compile(r"(?<!\w)" + body + r"(?!\w)")


def jaccard(a: Set[str], b: Set[str]) -> float:
    return 1.0 if not a and not b else len(a & b) / len(a | b)


# ---------------------------------------------------------------------------
# Test
# ---------------------------------------------------------------------------
local = SolrClient(LOCAL_URL)
testing = SolrClient(TESTING_URL, TESTING_USER, TESTING_PASSWORD) if TESTING_USER and TESTING_PASSWORD else None
NEEDS_TESTING = unittest.skipIf(testing is None, "thiếu SOLR_TESTING_USER / SOLR_TESTING_PASSWORD")


@NEEDS_TESTING
class SchemaParityTests(unittest.TestCase):
    """`search_text` phải cấu hình giống nhau ở hai môi trường thì kết quả mới giống nhau."""

    def test_search_text_type(self):
        self.assertEqual(local.field_type(SEARCH_FIELD), SEARCH_FIELD_TYPE, "local")
        self.assertEqual(testing.field_type(SEARCH_FIELD), SEARCH_FIELD_TYPE, "testing")

    def test_text_vi_analyzer_identical(self):
        self.assertEqual(local.field_type_definition(SEARCH_FIELD_TYPE), testing.field_type_definition(SEARCH_FIELD_TYPE))

    def test_same_dataset_size(self):
        self.assertEqual(local.count("*:*"), testing.count("*:*"), "hai môi trường có số document khác nhau")


@NEEDS_TESTING
class SearchParityTests(unittest.TestCase):
    """Mọi query phải trả cùng số lượng và cùng tập id ở local và testing."""

    def test_cases(self):
        for case in CASES:
            with self.subTest(case=case.name):
                local_count, testing_count = local.count(case.q), testing.count(case.q)
                self.assertEqual(local_count, testing_count, f"local={local_count} testing={testing_count}")
                local_ids, testing_ids = local.all_ids(case.q), testing.all_ids(case.q)
                if local_ids is None or testing_ids is None:
                    continue  # quá lớn: chỉ so số lượng
                only_local, only_testing = local_ids - testing_ids, testing_ids - local_ids
                self.assertFalse(only_local or only_testing,
                                 f"chỉ local: {len(only_local)} {sorted(only_local)[:2]}, "
                                 f"chỉ testing: {len(only_testing)} {sorted(only_testing)[:2]}")


class LocalFacetTests(unittest.TestCase):
    """Facet word cloud và hashtag trên field `content` (chỉ có ở local)."""

    def test_content_field_type(self):
        self.assertEqual(local.field_type(CONTENT_FIELD), CONTENT_FIELD_TYPE)

    def test_hashtags_facet(self):
        buckets = local.facet(CONTENT_FIELD, **{"facet.prefix": HASHTAG_FACET_PREFIX})
        self.assertTrue(buckets, "không có hashtag nào")
        self.assertTrue(all(term.startswith(HASHTAG_FACET_PREFIX) for term in buckets))
        for term, count in list(buckets.items())[:5]:
            truth = self._docs_with(term)
            recall = min(count, truth) / truth if truth else 1.0
            self.assertGreaterEqual(recall, HASHTAG_MIN_RECALL, f"{term}: facet={count} thực tế={truth}")

    def test_phrases_facet(self):
        buckets = local.facet(CONTENT_FIELD, **{"facet.matches": PHRASE_FACET_MATCHES})
        self.assertTrue(buckets, "không có cụm từ nào")
        self.assertTrue(all(" " in term and not term.startswith(HASHTAG_FACET_PREFIX) for term in buckets))
        for term, count in list(buckets.items())[:5]:
            truth = self._docs_with(term)
            recall = min(count, truth) / truth if truth else 1.0
            self.assertGreaterEqual(recall, PHRASE_MIN_RECALL, f"{term}: facet={count} thực tế={truth}")

    @staticmethod
    def _docs_with(term: str) -> int:
        """Số document có `content` (đã lưu) chứa nguyên cụm/hashtag — đáp án độc lập với Solr analyzer."""
        pattern = whole_word_pattern(term)
        return sum(1 for doc in local.scan("*:*", f"{ID_FIELD},{CONTENT_FIELD}")
                   if pattern.search(normalize_text(doc.get(CONTENT_FIELD, "")).casefold()))


def print_report():
    """In bảng so sánh số lượng và độ giống nhau (Jaccard) giữa hai môi trường."""
    print(f"{'case':26} {'local':>8} {'testing':>8} {'jaccard':>8} {'match':>6}")
    for case in CASES:
        lc, tc = local.count(case.q), testing.count(case.q)
        li, ti = local.all_ids(case.q), testing.all_ids(case.q)
        score = f"{jaccard(li, ti):.3f}" if li is not None and ti is not None else "-"
        print(f"{case.name:26} {lc:>8} {tc:>8} {score:>8} {'OK' if lc == tc and score in ('1.000', '-') else 'DIFF':>6}")


if __name__ == "__main__":
    if sys.platform == "win32":
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    if "--report" in sys.argv:
        print_report()
    else:
        unittest.main(verbosity=2)
