"""KFCC 지역별 최고 예금금리 수집기.
사용: python collector.py --sample      # 금고 5곳만 조회(연결·파싱 검증)
      python collector.py               # 전체 수집 후 data/latest.json 갱신
"""
import argparse, json, sys, time, threading, datetime, pathlib
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import requests
from kfcc_parser import parse_list, parse_rates, PRODUCTS

BASE = "https://www.kfcc.co.kr"
QUERY_REGIONS = ["서울", "부산", "대구", "인천", "광주", "대전", "울산", "세종",
                 "경기", "강원", "충북", "충남", "전북", "전남", "경북", "경남", "제주"]
REGION_LABEL = {"광주": "전남광주", "전남": "전남광주"}   # 지도 표기 기준 통합
REGION_ORDER = []
for _r in QUERY_REGIONS:
    _l = REGION_LABEL.get(_r, _r)
    if _l not in REGION_ORDER:
        REGION_ORDER.append(_l)
KST = datetime.timezone(datetime.timedelta(hours=9))
_local = threading.local()


def session():
    if not hasattr(_local, "s"):
        s = requests.Session()
        s.headers.update({"User-Agent": "Mozilla/5.0", "Referer": BASE + "/map/main.do"})
        s.get(BASE + "/map/main.do", timeout=30)
        _local.s = s
    return _local.s


def retry(fn, tries=3):
    for i in range(tries):
        try:
            return fn()
        except Exception:
            if i == tries - 1:
                raise
            time.sleep(2 ** i)


def fetch_list(r1):
    def f():
        r = session().get(BASE + "/map/list.do", params={"r1": r1, "r2": ""}, timeout=60)
        r.raise_for_status(); r.encoding = "utf-8"; return r.text
    return retry(f)


def fetch_rates(code):
    def f():
        r = session().post(BASE + "/map/goods_19.do",
                           data={"tabInfo": "", "OPEN_TRMID": code, "gubuncode": "13"}, timeout=60)
        r.raise_for_status(); r.encoding = "utf-8"; return r.text
    return retry(f)


def aggregate(pairs, names, rates):
    """pairs: {(지역,금고코드)}, names: {코드:금고명}, rates: {코드:{상품:금리}} -> 지역·상품별 최고 금리 레코드."""
    best = {}
    for region, code in sorted(pairs):
        if code not in rates:
            continue
        for p in PRODUCTS:
            v = rates[code].get(p, 0.0)
            cur = best.get((region, p))
            if cur is None or v > cur["rate"]:
                best[(region, p)] = {"rate": v, "codes": [code]}
            elif v == cur["rate"]:
                cur["codes"].append(code)
    out = []
    for region in REGION_ORDER:
        for p in PRODUCTS:
            b = best.get((region, p))
            if b is None:
                continue
            nm = sorted({names[c] for c in b["codes"]}) if b["rate"] > 0 else []
            out.append({"region": region, "product": p, "rate": b["rate"], "names": nm})
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sample", action="store_true")
    ap.add_argument("--include-all", action="store_true", help="지역 금고 외 직장·조합 금고 등도 포함")
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--delay", type=float, default=0.5)
    ap.add_argument("--out", default="data")
    a = ap.parse_args()

    pairs, names, types = set(), {}, Counter()
    for r1 in QUERY_REGIONS:
        for row in parse_list(fetch_list(r1)):
            types[row["type"] or "(없음)"] += 1
            if not a.include_all and row["type"] != "지역":
                continue
            pairs.add((REGION_LABEL.get(row["r1"], row["r1"]), row["code"]))
            names[row["code"]] = row["name"]
        time.sleep(a.delay)
    codes = sorted({c for _, c in pairs})
    print("금고 구분별 행 수(전체):", dict(types))
    print(f"금고 목록: 지역-금고 {len(pairs)}건, 고유 금고코드 {len(codes)}건")
    if a.sample:
        codes = codes[:: max(1, len(codes) // 5)][:5]

    def job(code):
        time.sleep(a.delay)
        try:
            return parse_rates(fetch_rates(code))
        except Exception:
            return None

    rates, fails = {}, []
    with ThreadPoolExecutor(a.workers) as ex:
        for i, (code, res) in enumerate(zip(codes, ex.map(job, codes)), 1):
            (fails.append(code) if res is None else rates.__setitem__(code, res))
            if i % 100 == 0:
                print(f"진행 {i}/{len(codes)} (실패 {len(fails)})", flush=True)
    if a.sample:
        for c in codes:
            print(c, names[c], rates.get(c))
        return
    zero = sum(1 for r in rates.values() if r["정기예탁금"] == 0)
    if len(fails) > 0.05 * len(codes) or zero > 0.3 * max(1, len(rates)):
        sys.exit(f"수집 검증 실패(실패 {len(fails)}건, 정기예탁금 0% {zero}건) - 기존 데이터 유지")
    now = datetime.datetime.now(KST)
    doc = {"collected_at": now.strftime("%Y-%m-%d %H:%M"), "basis": "12개월 이상 기본이율(세전, 정기예탁금은 만기지급식)",
           "failed_codes": fails, "records": aggregate(pairs, names, rates)}
    out = pathlib.Path(a.out); (out / "history").mkdir(parents=True, exist_ok=True)
    txt = json.dumps(doc, ensure_ascii=False, indent=1)
    (out / "latest.json").write_text(txt, encoding="utf-8")
    (out / "latest.js").write_text("window.KFCC_DATA=" + txt + ";", encoding="utf-8")  # 웹페이지(index.html)용
    (out / "history" / f"{now:%Y-%m-%d}.json").write_text(txt, encoding="utf-8")
    print("완료", len(doc["records"]), "건")


if __name__ == "__main__":
    main()
