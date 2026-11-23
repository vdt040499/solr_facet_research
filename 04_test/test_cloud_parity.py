#!/usr/bin/env python3
"""
Kiểm tra text_vi_cloud (search_text_exactly_cloud) cho kết quả query giống text_vi_exactly
(search_text_exactly), dùng Field Analysis API của Solr nên không cần reindex.

Phrase query chỉ phụ thuộc cặp (term, position). Với mỗi giá trị search_text lấy ngẫu nhiên:
  - mọi cặp (term, position) của _exactly phải có trong _cloud   (không mất kết quả)
  - cặp dư ra ở _cloud chỉ được là từ ghép (term có dấu cách)     (không thêm kết quả lạ)

Biến môi trường:
  SOLR_LOCAL_URL   mặc định http://localhost:8984/solr/topic_140975

Ví dụ:
  python 04_test/test_cloud_parity.py --sample 1000 --workers 16 --out parity.json
"""
import argparse
import json
import os
import sys
import threading
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed

import requests

LOCAL_URL = os.environ.get("SOLR_LOCAL_URL", "http://localhost:8984/solr/topic_140975")
FIELD_EXACT = "search_text_exactly"
FIELD_CLOUD = "search_text_exactly_cloud"
SOURCE_FIELD = "search_text"
COMPOUND_SEPARATOR = " "
RANDOM_SORT = "random_{seed} asc"  # dynamic field random_* trong schema
DEFAULT_SAMPLE = 1000
DEFAULT_WORKERS = 16
DEFAULT_SEED = 1234
DEFAULT_OUT = "cloud_parity_report.json"
REQUEST_TIMEOUT = 60
PROGRESS_EVERY = 100
REPORT_LIMIT = 20
TOP_COMPOUNDS = 40

_session = threading.local()


def http() -> requests.Session:
    if not hasattr(_session, "s"):
        _session.s = requests.Session()
    return _session.s


def final_pairs(url: str, field: str, value: str) -> Counter:
    """Trả về Counter các cặp (term, position) ở stage cuối của index analyzer."""
    resp = http().post(f"{url}/analysis/field", timeout=REQUEST_TIMEOUT,
                       data={"analysis.fieldname": field, "analysis.fieldvalue": value, "wt": "json"})
    resp.raise_for_status()
    stages = resp.json()["analysis"]["field_names"][field]["index"]
    return Counter((t["text"], t["position"]) for t in stages[-1])


def check_value(url: str, doc_id: str, value: str) -> dict:
    """So một giá trị search_text giữa hai field; trả về dict kết quả cho báo cáo."""
    exact = final_pairs(url, FIELD_EXACT, value)
    cloud = final_pairs(url, FIELD_CLOUD, value)
    missing = exact - cloud
    extra = cloud - exact
    unexpected = [pair for pair in extra if COMPOUND_SEPARATOR not in pair[0]]
    return {
        "id": doc_id,
        "ok": not missing and not unexpected,
        "missing_in_cloud": sorted(missing)[:REPORT_LIMIT],
        "extra_non_compound": sorted(unexpected)[:REPORT_LIMIT],
        "compounds": [term for (term, _), n in extra.items() if COMPOUND_SEPARATOR in term for _ in range(n)],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--url", default=LOCAL_URL)
    parser.add_argument("--sample", type=int, default=DEFAULT_SAMPLE, help="số doc lấy ngẫu nhiên")
    parser.add_argument("--workers", type=int, default=DEFAULT_WORKERS, help="số request song song")
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED, help="đổi seed để lấy mẫu khác")
    parser.add_argument("--out", default=DEFAULT_OUT, help="file JSON báo cáo chi tiết")
    args = parser.parse_args()

    docs = http().get(f"{args.url}/select", timeout=REQUEST_TIMEOUT, params={
        "q": f"{SOURCE_FIELD}:[* TO *]", "rows": args.sample, "fl": f"id,{SOURCE_FIELD}",
        "sort": RANDOM_SORT.format(seed=args.seed), "wt": "json"}).json()["response"]["docs"]
    jobs = [(d["id"], v) for d in docs for v in d.get(SOURCE_FIELD, []) if v and v.strip()]
    print(f"{len(docs)} doc, {len(jobs)} giá trị {SOURCE_FIELD}, {args.workers} worker", flush=True)

    results, errors = [], []
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = {pool.submit(check_value, args.url, doc_id, value): doc_id for doc_id, value in jobs}
        for done, future in enumerate(as_completed(futures), 1):
            try:
                results.append(future.result())
            except Exception as e:  # noqa: BLE001 - ghi lại, chạy tiếp
                errors.append({"id": futures[future], "error": str(e)[:300]})
            if done % PROGRESS_EVERY == 0 or done == len(jobs):
                failed = sum(not r["ok"] for r in results)
                print(f"  {done}/{len(jobs)}  lệch={failed}  lỗi={len(errors)}", flush=True)

    failures = [r for r in results if not r["ok"]]
    compounds = Counter(t for r in results for t in r["compounds"])
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump({"checked": len(results), "failed": len(failures), "errors": errors,
                   "failures": [{k: v for k, v in r.items() if k != "compounds"} for r in failures],
                   "top_compounds": compounds.most_common(TOP_COMPOUNDS)}, fh, ensure_ascii=False, indent=1)

    print(f"\nĐã kiểm tra {len(results)} giá trị: khớp {len(results) - len(failures)}, "
          f"lệch {len(failures)}, lỗi request {len(errors)}")
    print(f"Từ ghép khác nhau cloud thêm vào: {len(compounds)}  (top: "
          + ", ".join(t for t, _ in compounds.most_common(10)) + ")")
    print(f"Báo cáo chi tiết: {args.out}")
    return 0 if not failures and not errors else 1


if __name__ == "__main__":
    sys.exit(main())
