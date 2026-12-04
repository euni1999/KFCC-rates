"""KFCC 거치식예탁금(gubuncode=13) 응답 HTML에서 대상 3개 상품의 12개월 이상 기본이율 추출."""
import re
from bs4 import BeautifulSoup

PRODUCTS = ["정기예탁금", "Block예금", "MG더뱅킹정기예금"]
TARGET_TERM = "12개월 이상"          # 비교 기준 계약기간
RATE_COL_KEY = {"정기예탁금": "만기지급식"}  # 그 외 상품은 '기본이율' 단일 열


def _txt(el):
    return re.sub(r"\s+", "", el.get_text())


def _rate(s):
    m = re.search(r"([\d.]+)\s*%", s)
    return float(m.group(1)) if m else None


def parse_rates(html):
    """반환: {상품명: 금리(%)}. 미취급·미존재 상품은 0.0."""
    soup = BeautifulSoup(html, "lxml")
    result = {p: 0.0 for p in PRODUCTS}
    for tbl in soup.find_all("table"):
        cap = tbl.find("caption")
        name = cap.get_text(strip=True) if cap else ""
        if name not in PRODUCTS:
            continue
        heads = [_txt(th) for th in tbl.find_all("th")]
        # 해지이율·만기후이율 표는 '계약기간' 헤더가 없으므로 제외
        if "계약기간" not in heads:
            continue
        key = RATE_COL_KEY.get(name, "기본이율")
        col = next((i for i, h in enumerate(heads) if key in h), None)
        if col is None:
            continue
        for tr in tbl.find("tbody").find_all("tr"):
            tds = tr.find_all("td")
            if len(tds) == len(heads):   # 첫 행: 상품명 셀(rowspan) 포함
                tds = tds[1:]
            if len(tds) < col or _txt(tds[0]) != re.sub(r"\s+", "", TARGET_TERM):
                continue
            r = _rate(tds[col - 1].get_text())
            result[name] = r if r is not None else 0.0
    return result


def parse_list(html):
    """list.do 응답에서 금고 목록 추출. 각 <tr class="ac"> 내부 숨김 span(title=키)을 사용."""
    soup = BeautifulSoup(html, "lxml")
    rows = []
    for tr in soup.find_all("tr", class_="ac"):
        d = {sp["title"]: sp.get_text(strip=True) for sp in tr.find_all("span", title=True)}
        if d.get("gmgoCd"):
            rows.append({
                "code": d["gmgoCd"],
                "name": d.get("gmgoNm") or d.get("name", ""),
                "divCd": d.get("divCd", ""),
                "type": d.get("gmgoType", ""),
                "addr": d.get("addr", ""),
                "r1": d.get("r1", ""),
                "r2": d.get("r2", ""),
            })
    return rows
