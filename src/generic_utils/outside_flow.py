"""Outside flow: dated records from outside TradingView, per panel-store name and day.

The panel store sees only what TradingView prints. This store adds what companies, their insiders and the tape file
elsewhere, each with its own date, so a reader can ask whether that flow led later returns:

- ``filings``: every SEC filing of a listed company by form (EDGAR full index, one ``form.gz`` per quarter; finished
  quarters are fetched once, the current one again each day). Form families (recipe ``families``): 8-Ks (material
  events and results releases: the corporate news flow), Form 4 / 144 / 3 (insider activity, sale notices, new
  insiders), 13D / 13G (active and passive 5% holders), registrations and prospectus takedowns (offerings), late-filing
  notices, merger / tender filings, proxy contests, issuer tenders, delistings.
- ``insider_tx``: open-market purchases (P) and sales (S) from the SEC insider-transaction data sets (quarterly zips;
  links read from the SEC listing page), with the owner's role and the filing's 10b5-1 flag; quarters the data sets do
  not cover yet are read from the Form 4 documents themselves (``--form4``, resumable, ``insider_done``).
- ``short_volume``: FINRA Reg SHO daily short-sale volume (consolidated NMS file per trading day).
- ``headlines`` / ``headline_symbols``: the TradingView US stock headline stream (newest 200 items, about a day and a
  half), kept from the first call on (13 Dec 2026): forward collection only, the feed has no history. ``tone`` per
  headline = recipe up words minus down words in the title (a transparent count, not a model).
- ``sec_tickers`` / ``symbol_map``: CIK <-> ticker (SEC company_tickers_exchange.json) joined to the store's
  EXCHANGE:TICKER ids by ticker (class separators normalised); an id with no listed match stays unmapped and is counted.
- ``features``: one row per store (as_of, symbol) on the recipe's exchanges. Point in time: a filing counts from the
  store day after its filing date, an insider trade from the day after its Form 4 was filed, short volume through the
  trading day before ``as_of``. A window the data does not cover is NULL, not zero (insider columns past the newest
  data set or Form 4 read; filing windows before the first fetched quarter).

Counts, sums and ratios only: no score, no 0-100, no cutoff. Every request carries the recipe's generic user agent.
Knobs: config/generic_utils/outside_flow.json.
"""

from __future__ import annotations

import gzip
import io
import json
import re
import time
import xml.etree.ElementTree as ET
import zipfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Iterable, Iterator, Mapping, Sequence

from generic_utils.series import qident

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_RECIPE = REPO_ROOT / "config" / "generic_utils" / "outside_flow.json"

Fetch = Callable[[str], "bytes | None"]


def load_recipe(path: str | Path | None = None) -> dict[str, Any]:
    return json.loads(Path(path or DEFAULT_RECIPE).read_text(encoding="utf-8"))


def store_path(recipe: Mapping[str, Any]) -> Path:
    p = Path(str(recipe.get("path") or "logs/tradingview_analysis/outside_flow/outside_flow.duckdb"))
    return p if p.is_absolute() else REPO_ROOT / p


def http_fetch(recipe: Mapping[str, Any]) -> Fetch:
    """GET with the recipe's generic user agent, a pause between requests and retries. None on a 403 / 404."""
    import requests

    session = requests.Session()
    session.headers.update({"User-Agent": str(recipe.get("user_agent") or "research-client"),
                            "Accept-Encoding": "gzip, deflate"})
    pause = float(0.15 if recipe.get("pause_seconds") is None else recipe["pause_seconds"])
    retries = max(1, int(recipe.get("retries") or 3))  # attempts; at least one

    def fetch(url: str) -> bytes | None:
        for attempt in range(retries):
            time.sleep(pause)
            try:
                resp = session.get(url, timeout=60)
            except requests.RequestException:
                time.sleep(2.0 * (attempt + 1))
                continue
            if resp.status_code in (403, 404):
                return None
            if resp.status_code == 429 or resp.status_code >= 500:
                time.sleep(5.0 * (attempt + 1))
                continue
            resp.raise_for_status()
            return resp.content
        return None

    return fetch


def ticker_key(ticker: Any) -> str:
    """One key for a ticker across sources: upper case, class separators ('-', '/', '.') as '.'."""
    return re.sub(r"[-/]", ".", str(ticker or "").strip().upper())


# --- schema -------------------------------------------------------------------------------------------------


def connect(recipe: Mapping[str, Any], *, read_only: bool = False) -> Any:
    import duckdb

    path = store_path(recipe)
    if read_only:
        return duckdb.connect(str(path), read_only=True)
    path.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(path))
    con.execute("CREATE TABLE IF NOT EXISTS sources_log (source VARCHAR, key VARCHAR, fetched_at TIMESTAMP, rows BIGINT, note VARCHAR)")
    con.execute("CREATE TABLE IF NOT EXISTS sec_tickers (cik BIGINT, name VARCHAR, ticker VARCHAR, exchange VARCHAR, tkey VARCHAR)")
    con.execute("CREATE TABLE IF NOT EXISTS filings (cik BIGINT, form VARCHAR, filed DATE, accession VARCHAR, company VARCHAR, "
                "file VARCHAR, quarter VARCHAR)")
    con.execute("CREATE TABLE IF NOT EXISTS insider_tx (accession VARCHAR, issuer_cik BIGINT, filed DATE, trans_date DATE, "
                "code VARCHAR, shares DOUBLE, price DOUBLE, value DOUBLE, acq_disp VARCHAR, owner_cik VARCHAR, "
                "officer BOOLEAN, director BOOLEAN, ten_pct BOOLEAN, title VARCHAR, plan BOOLEAN, source VARCHAR)")
    con.execute("CREATE TABLE IF NOT EXISTS insider_done (accession VARCHAR, filed DATE, n BIGINT, source VARCHAR)")
    con.execute("CREATE TABLE IF NOT EXISTS short_volume (day DATE, tkey VARCHAR, short_vol DOUBLE, exempt_vol DOUBLE, total_vol DOUBLE)")
    con.execute("CREATE TABLE IF NOT EXISTS headlines (id VARCHAR, published TIMESTAMP, provider VARCHAR, title VARCHAR, "
                "tone INTEGER, fetched_at TIMESTAMP)")
    con.execute("CREATE TABLE IF NOT EXISTS headline_symbols (id VARCHAR, symbol VARCHAR)")
    return con


def _insert(con: Any, table: str, rows: list[tuple], extra: tuple = ()) -> None:
    """Bulk insert (a DataFrame scan: executemany is row by row in DuckDB). ``extra`` values end every row."""
    if not rows:
        return
    import pandas as pd

    cols = [r[0] for r in con.execute(f"DESCRIBE {qident(table)}").fetchall()]
    frame = pd.DataFrame([tuple(r) + tuple(extra) for r in rows], columns=cols, dtype=object)
    con.register("_rows", frame)
    try:
        con.execute(f"INSERT INTO {qident(table)} SELECT * FROM _rows")
    finally:
        con.unregister("_rows")


def _log(con: Any, source: str, key: str, rows: int, note: str = "") -> None:
    con.execute("DELETE FROM sources_log WHERE source = ? AND key = ?", [source, key])
    con.execute("INSERT INTO sources_log VALUES (?, ?, ?, ?, ?)",
                [source, key, datetime.now(timezone.utc).replace(tzinfo=None), rows, note])


def _logged(con: Any, source: str) -> dict[str, tuple[datetime, int, str]]:
    return {r[0]: (r[1], r[2], r[3]) for r in con.execute(
        "SELECT key, fetched_at, rows, note FROM sources_log WHERE source = ?", [source]).fetchall()}


# --- SEC tickers and the form index ---------------------------------------------------------------------------


def load_tickers(con: Any, recipe: Mapping[str, Any], fetch: Fetch) -> int:
    raw = fetch(str(recipe["sec"]["tickers_url"]))
    if not raw:
        return 0
    data = json.loads(raw.decode("utf-8"))
    idx = {name: i for i, name in enumerate(data["fields"])}
    rows = [(int(r[idx["cik"]]), r[idx["name"]], r[idx["ticker"]], r[idx["exchange"]], ticker_key(r[idx["ticker"]]))
            for r in data["data"] if r[idx["ticker"]]]
    con.execute("DELETE FROM sec_tickers")
    _insert(con, "sec_tickers", rows)
    _log(con, "sec_tickers", "all", len(rows))
    return len(rows)


_INDEX_LINE = re.compile(r"^(?P<form>\S+(?: \S+)*)\s{2,}(?P<company>.*?)\s{2,}(?P<cik>\d+)\s+"
                         r"(?P<filed>\d{4}-\d{2}-\d{2})\s+(?P<file>edgar/\S+)\s*$")


def parse_form_index(text: str) -> Iterator[tuple[str, str, int, date, str]]:
    """(form, company, cik, filed, file) per line of an EDGAR full-index ``form.idx``."""
    for line in text.splitlines():
        m = _INDEX_LINE.match(line)
        if m:
            yield (m["form"], m["company"].strip(), int(m["cik"]), date.fromisoformat(m["filed"]), m["file"])


def quarters(first: date, last: date) -> list[tuple[int, int]]:
    out, y, q = [], first.year, (first.month - 1) // 3 + 1
    while (y, q) <= (last.year, (last.month - 1) // 3 + 1):
        out.append((y, q))
        y, q = (y + 1, 1) if q == 4 else (y, q + 1)
    return out


def _quarter_end(y: int, q: int) -> date:
    return (date(y + 1, 1, 1) if q == 4 else date(y, 3 * q + 1, 1)) - timedelta(days=1)


def family_forms(recipe: Mapping[str, Any]) -> dict[str, str]:
    """form -> family (the first family that names it)."""
    out: dict[str, str] = {}
    for fam, spec in (recipe.get("families") or {}).items():
        for form in spec.get("forms") or []:
            out.setdefault(str(form), str(fam))
    return out


def load_sec_index(con: Any, recipe: Mapping[str, Any], fetch: Fetch, today: date) -> dict[str, Any]:
    """Every quarter from ``first_day``: finished quarters once, the current one again once a day. Keeps the forms of
    the recipe's families filed by a company on a listed exchange."""
    first = date.fromisoformat(str(recipe.get("first_day") or "2025-10-01"))
    done = _logged(con, "sec_index")
    forms = family_forms(recipe)
    listed = {int(r[0]) for r in con.execute(
        f"SELECT cik FROM sec_tickers WHERE exchange IN ({', '.join('?' for _ in recipe['sec']['listed_exchanges'])})",
        list(recipe["sec"]["listed_exchanges"])).fetchall()}
    out: dict[str, Any] = {}
    for y, q in quarters(first, today):
        key = f"{y}Q{q}"
        finished = _quarter_end(y, q) < today
        seen = done.get(key)
        if seen and (finished and seen[2] == "complete" or seen[0].date() >= today):
            continue
        raw = fetch(str(recipe["sec"]["index_url"]).format(year=y, quarter=q))
        if not raw:
            out[key] = "missing"
            continue
        text = gzip.decompress(raw).decode("latin-1") if raw[:2] == b"\x1f\x8b" else raw.decode("latin-1")
        rows = []
        for form, company, cik, filed, file in parse_form_index(text):
            if form in forms and cik in listed:
                accession = file.rsplit("/", 1)[-1].removesuffix(".txt")
                rows.append((cik, form, filed, accession, company, file, key))
        con.execute("DELETE FROM filings WHERE quarter = ?", [key])
        _insert(con, "filings", rows)
        _log(con, "sec_index", key, len(rows), "complete" if finished else "partial")
        out[key] = len(rows)
    return out


# --- insider transactions -------------------------------------------------------------------------------------


def insider_links(html: str, base: str = "https://www.sec.gov") -> dict[str, str]:
    """quarter label ('2026q3') -> zip URL from the SEC listing page."""
    out: dict[str, str] = {}
    for href in re.findall(r'href="([^"]*?(\d{4}q[1-4])_form345\.zip)"', html):
        url, label = href
        out[label] = url if url.startswith("http") else base + url
    return out


def _sec_date(text: str) -> date | None:
    text = (text or "").strip()
    for fmt in ("%d-%b-%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(text.title() if fmt == "%d-%b-%Y" else text, fmt).date()
        except ValueError:
            continue
    return None


def _num(text: Any) -> float | None:
    try:
        v = float(str(text).strip())
    except (TypeError, ValueError):
        return None
    return v


def _tsv(z: zipfile.ZipFile, name: str) -> Iterator[dict[str, str]]:
    member = next(n for n in z.namelist() if n.upper().endswith(name))
    with z.open(member) as fh:
        reader = io.TextIOWrapper(fh, encoding="utf-8", errors="replace")
        head = reader.readline().rstrip("\r\n").split("\t")
        for line in reader:
            yield dict(zip(head, line.rstrip("\r\n").split("\t")))


def parse_insider_zip(raw: bytes, buy: str = "P", sell: str = "S") -> list[tuple]:
    """Open-market purchase / sale rows of a Form 345 data-set zip (Form 4 and 4/A, non-derivative)."""
    z = zipfile.ZipFile(io.BytesIO(raw))
    subs = {}
    for r in _tsv(z, "SUBMISSION.TSV"):
        if r.get("DOCUMENT_TYPE") in ("4", "4/A"):
            subs[r["ACCESSION_NUMBER"]] = (_num(r.get("ISSUERCIK")), _sec_date(r.get("FILING_DATE", "")),
                                           str(r.get("AFF10B5ONE") or "").strip() in ("1", "true", "True"))
    owners: dict[str, list] = {}
    for r in _tsv(z, "REPORTINGOWNER.TSV"):
        acc = r.get("ACCESSION_NUMBER")
        if acc not in subs:
            continue
        rel = str(r.get("RPTOWNER_RELATIONSHIP") or "")
        rec = owners.setdefault(acc, [r.get("RPTOWNERCIK"), False, False, False, r.get("RPTOWNER_TITLE") or ""])
        rec[1] |= "Officer" in rel
        rec[2] |= "Director" in rel
        rec[3] |= "TenPercent" in rel
    rows = []
    for r in _tsv(z, "NONDERIV_TRANS.TSV"):
        acc = r.get("ACCESSION_NUMBER")
        code = str(r.get("TRANS_CODE") or "").strip()
        if acc not in subs or code not in (buy, sell):
            continue
        cik, filed, plan = subs[acc]
        shares, price = _num(r.get("TRANS_SHARES")), _num(r.get("TRANS_PRICEPERSHARE"))
        value = shares * price if shares and price and price > 0 else None
        own = owners.get(acc) or [None, False, False, False, ""]
        rows.append((acc, int(cik) if cik else None, filed, _sec_date(r.get("TRANS_DATE", "")), code, shares, price, value,
                     r.get("TRANS_ACQUIRED_DISP_CD"), own[0], own[1], own[2], own[3], own[4], plan))
    return rows


def load_insider_sets(con: Any, recipe: Mapping[str, Any], fetch: Fetch) -> dict[str, Any]:
    spec = dict(recipe.get("insider") or {})
    page = fetch(str(recipe["sec"]["insider_page"]))
    if not page:
        return {"page": "missing"}
    links = insider_links(page.decode("utf-8", errors="replace"))
    done = _logged(con, "insider_set")
    first = str(spec.get("first_quarter") or "2025q4")
    out: dict[str, Any] = {}
    for label in sorted(links):
        if label < first or label in done:
            continue
        raw = fetch(links[label])
        if not raw:
            out[label] = "missing"
            continue
        rows = parse_insider_zip(raw, str(spec.get("buy_code") or "P"), str(spec.get("sell_code") or "S"))
        source = f"dataset:{label}"
        con.execute("DELETE FROM insider_tx WHERE source = ?", [source])
        _insert(con, "insider_tx", rows, (source,))
        y, q = int(label[:4]), int(label[-1])
        _log(con, "insider_set", label, len(rows), _quarter_end(y, q).isoformat())
        out[label] = len(rows)
    return out


def _quarter_start(label: str) -> date:
    """'2026q3' / '2026Q3' -> 2026-07-01."""
    return date(int(label[:4]), 3 * int(label[-1]) - 2, 1)


def coverage_start(con: Any, source: str) -> date | None:
    """The first day the fetched quarters of ``source`` (sec_index, insider_set) cover."""
    row = con.execute("SELECT min(key) FROM sources_log WHERE source = ?", [source]).fetchone()
    return _quarter_start(row[0]) if row and row[0] else None


def insider_dataset_end(con: Any) -> date | None:
    row = con.execute("SELECT max(note) FROM sources_log WHERE source = 'insider_set'").fetchone()
    return date.fromisoformat(row[0]) if row and row[0] else None


def _flag(node: ET.Element | None) -> bool:
    return node is not None and str(node.text or "").strip().lower() in ("1", "true")


def _val(node: ET.Element | None, path: str) -> str | None:
    if node is None:
        return None
    found = node.find(path)
    return None if found is None or found.text is None else found.text.strip()


def parse_form4_xml(text: str, accession: str, filed: date, buy: str = "P", sell: str = "S") -> list[tuple]:
    """Open-market purchase / sale rows of one Form 4 full-submission text (its ownershipDocument)."""
    m = re.search(r"<ownershipDocument>.*?</ownershipDocument>", text, re.S)
    if not m:
        return []
    try:
        doc = ET.fromstring(m.group(0))
    except ET.ParseError:
        return []
    cik = _num(_val(doc, "issuer/issuerCik"))
    plan = _flag(doc.find("aff10b5One"))
    officer = director = ten = False
    owner_cik, title = None, ""
    for owner in doc.findall("reportingOwner"):
        owner_cik = owner_cik or _val(owner, "reportingOwnerId/rptOwnerCik")
        rel = owner.find("reportingOwnerRelationship")
        officer |= _flag(rel.find("isOfficer")) if rel is not None else False
        director |= _flag(rel.find("isDirector")) if rel is not None else False
        ten |= _flag(rel.find("isTenPercentOwner")) if rel is not None else False
        title = title or (_val(rel, "officerTitle") or "")
    rows = []
    for tx in doc.findall("nonDerivativeTable/nonDerivativeTransaction"):
        code = _val(tx, "transactionCoding/transactionCode") or ""
        if code not in (buy, sell):
            continue
        shares = _num(_val(tx, "transactionAmounts/transactionShares/value"))
        price = _num(_val(tx, "transactionAmounts/transactionPricePerShare/value"))
        value = shares * price if shares and price and price > 0 else None
        rows.append((accession, int(cik) if cik else None, filed, _sec_date(_val(tx, "transactionDate/value") or ""), code,
                     shares, price, value, _val(tx, "transactionAmounts/transactionAcquiredDisposedCode/value"),
                     owner_cik, officer, director, ten, title, plan))
    return rows


def load_form4_recent(con: Any, recipe: Mapping[str, Any], fetch: Fetch, *, max_filings: int | None = None) -> dict[str, Any]:
    """Form 4 documents of listed issuers filed after the newest data set, oldest first, up to ``max_filings`` per
    run. Resumable: each fetched accession goes into ``insider_done``."""
    spec = dict((recipe.get("insider") or {}).get("form4_xml") or {})
    end = insider_dataset_end(con)
    if end is None:
        return {"form4": "no data set yet"}
    forms = list(spec.get("forms") or ["4", "4/A"])
    cap = int(max_filings if max_filings is not None else spec.get("max_per_run") or 4000)
    pending = con.execute(
        f"""SELECT accession, min(filed), min(file) FROM filings f
            WHERE form IN ({', '.join('?' for _ in forms)}) AND filed > ?
              AND accession NOT IN (SELECT accession FROM insider_done)
            GROUP BY accession ORDER BY min(filed), accession LIMIT ?""", forms + [end, cap]).fetchall()
    buy, sell = str((recipe.get("insider") or {}).get("buy_code") or "P"), str((recipe.get("insider") or {}).get("sell_code") or "S")
    n_rows = failed = 0
    for accession, filed, file in pending:
        raw = fetch(str(recipe["sec"]["archive_url"]).format(file=file))
        if raw is None:
            failed += 1
            continue
        rows = parse_form4_xml(raw.decode("utf-8", errors="replace"), accession, filed, buy, sell)
        _insert(con, "insider_tx", rows, ("form4_xml",))
        con.execute("INSERT INTO insider_done VALUES (?, ?, ?, 'form4_xml')", [accession, filed, len(rows)])
        n_rows += len(rows)
    left = con.execute(
        f"SELECT count(DISTINCT accession) FROM filings WHERE form IN ({', '.join('?' for _ in forms)}) AND filed > ? "
        "AND accession NOT IN (SELECT accession FROM insider_done)", forms + [end]).fetchone()[0]
    return {"fetched": len(pending) - failed, "failed": failed, "rows": n_rows, "left": left,
            "through": insider_through(con).isoformat() if insider_through(con) else None}


def insider_through(con: Any) -> date | None:
    """The last filing day the insider table covers in full: the newest data set's quarter end, extended by the Form 4
    reads up to the day before the oldest Form 4 still unread (or the newest indexed filing day when none is)."""
    end = insider_dataset_end(con)
    if end is None:
        return None
    oldest_left = con.execute(
        "SELECT min(filed) FROM filings WHERE form IN ('4', '4/A') AND filed > ? "
        "AND accession NOT IN (SELECT accession FROM insider_done)", [end]).fetchone()[0]
    if oldest_left is not None:
        return max(end, oldest_left - timedelta(days=1))
    newest = con.execute("SELECT max(filed) FROM filings").fetchone()[0]
    return max(end, newest) if newest else end


# --- short volume -----------------------------------------------------------------------------------------------


def parse_short_volume(text: str) -> list[tuple]:
    rows = []
    for line in text.splitlines()[1:]:
        parts = line.split("|")
        if len(parts) < 5 or not parts[0].isdigit():
            continue
        sym = parts[1]
        if not sym or any(c.islower() for c in sym):  # preferreds / when-issued carry lower-case suffixes
            continue
        day = date(int(parts[0][:4]), int(parts[0][4:6]), int(parts[0][6:8]))
        rows.append((day, ticker_key(sym), _num(parts[2]), _num(parts[3]), _num(parts[4])))
    return rows


def load_short_volume(con: Any, recipe: Mapping[str, Any], fetch: Fetch, today: date) -> dict[str, Any]:
    spec = dict(recipe.get("short_volume") or {})
    day = date.fromisoformat(str(spec.get("first_day") or "2026-01-02"))
    done = _logged(con, "short_volume")
    loaded = missing = 0
    while day < today:
        key = day.isoformat()
        if day.weekday() < 5 and key not in done:
            raw = fetch(str(spec["url"]).format(day=day.strftime("%Y%m%d")))
            if raw:
                rows = parse_short_volume(raw.decode("utf-8", errors="replace"))
                con.execute("DELETE FROM short_volume WHERE day = ?", [day])
                _insert(con, "short_volume", rows)
                _log(con, "short_volume", key, len(rows))
                loaded += 1
            elif (today - day).days > 4:  # a holiday: no file will come
                _log(con, "short_volume", key, 0, "no file")
                missing += 1
        day += timedelta(days=1)
    return {"days_loaded": loaded, "days_without_file": missing}


# --- headlines --------------------------------------------------------------------------------------------------


def title_tone(title: str, words: Mapping[str, Sequence[str]]) -> int:
    """Up words minus down words in a title (whole words, case-insensitive; a phrase counts as one)."""
    text = f" {re.sub(r'[^a-z0-9 ]+', ' ', str(title or '').lower())} "
    return sum(text.count(f" {w} ") for w in words.get("up") or []) - sum(text.count(f" {w} ") for w in words.get("down") or [])


def load_headlines(con: Any, recipe: Mapping[str, Any], fetch: Fetch) -> dict[str, Any]:
    spec = dict(recipe.get("headlines") or {})
    raw = fetch(str(spec["url"]))
    if not raw:
        return {"headlines": "missing"}
    items = (json.loads(raw.decode("utf-8")) or {}).get("items") or []
    have = {r[0] for r in con.execute("SELECT id FROM headlines").fetchall()}
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    words = dict(spec.get("tone_words") or {})
    rows, links = [], []
    for item in items:
        hid = str(item.get("id") or "")
        if not hid or hid in have or not item.get("published"):
            continue
        published = datetime.fromtimestamp(int(item["published"]), timezone.utc).replace(tzinfo=None)
        rows.append((hid, published, item.get("provider"), item.get("title"), title_tone(item.get("title") or "", words), now))
        links += [(hid, str(s.get("symbol"))) for s in item.get("relatedSymbols") or [] if s.get("symbol")]
    _insert(con, "headlines", rows)
    _insert(con, "headline_symbols", links)
    _log(con, "headlines", now.strftime("%Y-%m-%dT%H:%M"), len(rows))
    return {"new": len(rows), "items": len(items)}


# --- features -----------------------------------------------------------------------------------------------------


def feature_columns(recipe: Mapping[str, Any]) -> list[str]:
    cols = [f"{fam}_{w}" for fam, spec in (recipe.get("families") or {}).items() for w in spec.get("windows") or []]
    for w in (recipe.get("insider") or {}).get("windows") or []:
        cols += [f"ins_buyers_{w}", f"ins_officer_buyers_{w}", f"ins_buy_usd_{w}", f"ins_sell_usd_{w}",
                 f"ins_sell_noplan_usd_{w}", f"ins_buy_bp_{w}", f"ins_sell_bp_{w}", f"ins_sell_noplan_bp_{w}",
                 f"ins_net_bp_{w}"]
    for w in (recipe.get("short_volume") or {}).get("windows") or []:
        cols.append(f"svr_{w}")
    cols += ["svr_z", "svr_5_rel"]
    for w in (recipe.get("headlines") or {}).get("windows") or []:
        cols += [f"news_n_{w}", f"news_tone_{w}"]
    return cols


def build_features(con: Any, recipe: Mapping[str, Any], panel_store: str | Path) -> dict[str, Any]:
    """``symbol_map`` and ``features`` from the store's (as_of, symbol, mcap) rows on the recipe's exchanges."""
    exch = list((recipe.get("store_floor") or {}).get("exchanges") or ["NASDAQ", "NYSE", "AMEX"])
    listed = list(recipe["sec"]["listed_exchanges"])
    con.execute(f"ATTACH '{Path(panel_store).as_posix()}' AS st (READ_ONLY)")
    try:
        con.execute(f"""
            CREATE OR REPLACE TEMP TABLE keys AS
            SELECT as_of, symbol, mcap, regexp_replace(upper(split_part(symbol, ':', 2)), '[-/]', '.', 'g') AS tkey
            FROM st.panel WHERE split_part(symbol, ':', 1) IN ({', '.join('?' for _ in exch)})""", exch)
    finally:
        con.execute("DETACH st")
    con.execute(f"""
        CREATE OR REPLACE TABLE symbol_map AS
        WITH ids AS (SELECT DISTINCT symbol, tkey FROM keys),
             t AS (SELECT tkey, min(cik) AS cik, count(DISTINCT cik) AS n FROM sec_tickers
                   WHERE exchange IN ({', '.join('?' for _ in listed)}) GROUP BY tkey)
        SELECT ids.symbol, ids.tkey, CASE WHEN t.n = 1 THEN t.cik END AS cik FROM ids LEFT JOIN t USING (tkey)""", listed)
    fam_rows = [(form, fam) for form, fam in family_forms(recipe).items()]
    con.execute("CREATE OR REPLACE TEMP TABLE form_family (form VARCHAR, family VARCHAR)")
    _insert(con, "form_family", fam_rows)
    fams = {str(f): [int(w) for w in spec.get("windows") or []] for f, spec in (recipe.get("families") or {}).items()}
    max_fw = max([w for ws in fams.values() for w in ws] or [1])
    f_start = coverage_start(con, "sec_index")
    fexprs = [f"count(DISTINCT fa.accession) FILTER (WHERE fa.family = '{fam}' AND fa.filed >= k.as_of - {w}) AS {qident(f'{fam}_{w}')}"
              for fam, ws in fams.items() for w in ws]
    ins = dict(recipe.get("insider") or {})
    iws = [int(w) for w in ins.get("windows") or [30, 90]]
    buy, sell = str(ins.get("buy_code") or "P"), str(ins.get("sell_code") or "S")
    iexprs = []
    for w in iws:
        cond = f"t.filed >= k.as_of - {w}"
        iexprs += [f"count(DISTINCT t.owner_cik) FILTER (WHERE t.code = '{buy}' AND {cond}) AS ins_buyers_{w}",
                   f"count(DISTINCT t.owner_cik) FILTER (WHERE t.code = '{buy}' AND t.officer AND {cond}) AS ins_officer_buyers_{w}",
                   f"coalesce(sum(t.value) FILTER (WHERE t.code = '{buy}' AND {cond}), 0) AS ins_buy_usd_{w}",
                   f"coalesce(sum(t.value) FILTER (WHERE t.code = '{sell}' AND {cond}), 0) AS ins_sell_usd_{w}",
                   f"coalesce(sum(t.value) FILTER (WHERE t.code = '{sell}' AND NOT coalesce(t.plan, false) AND {cond}), 0) AS ins_sell_noplan_usd_{w}"]
    i_through = insider_through(con)
    i_start = coverage_start(con, "insider_set")
    sv = dict(recipe.get("short_volume") or {})
    sws = [int(w) for w in sv.get("windows") or [5, 20]]
    zd, zmin = int(sv.get("z_days") or 60), int(sv.get("min_z_days") or 20)
    sexprs = [f"sum(short_vol) OVER (PARTITION BY tkey ORDER BY day ROWS BETWEEN {w - 1} PRECEDING AND CURRENT ROW) "
              f"/ NULLIF(sum(total_vol) OVER (PARTITION BY tkey ORDER BY day ROWS BETWEEN {w - 1} PRECEDING AND CURRENT ROW), 0) AS svr_{w}"
              for w in sws]
    zwin = f"PARTITION BY tkey ORDER BY day ROWS BETWEEN {zd + 4} PRECEDING AND 5 PRECEDING"
    has_sv = con.execute("SELECT count(*) FROM short_volume").fetchone()[0] > 0
    fsel = []
    for fam, ws in fams.items():
        for w in ws:
            col = qident(f"{fam}_{w}")
            covered = f"k.as_of - {w} >= DATE '{f_start.isoformat()}'" if f_start else "FALSE"
            fsel.append(f"CASE WHEN k.cik IS NOT NULL AND {covered} THEN coalesce(fw.{col}, 0) END AS {col}")
    isel = []
    for w in iws:
        ok = (f"k.cik IS NOT NULL AND k.as_of - 1 <= DATE '{i_through.isoformat()}' AND k.as_of - {w} >= DATE '{i_start.isoformat()}'"
              if i_through and i_start else "FALSE")
        for c in ("ins_buyers", "ins_officer_buyers", "ins_buy_usd", "ins_sell_usd", "ins_sell_noplan_usd"):
            isel.append(f"CASE WHEN {ok} THEN coalesce(iw.{c}_{w}, 0) END AS {c}_{w}")
        for c, src in (("ins_buy_bp", "ins_buy_usd"), ("ins_sell_bp", "ins_sell_usd"), ("ins_sell_noplan_bp", "ins_sell_noplan_usd")):
            isel.append(f"CASE WHEN {ok} AND k.mcap > 0 THEN coalesce(iw.{src}_{w}, 0) / k.mcap * 1e4 END AS {c}_{w}")
        isel.append(f"CASE WHEN {ok} AND k.mcap > 0 THEN (coalesce(iw.ins_buy_usd_{w}, 0) - coalesce(iw.ins_sell_usd_{w}, 0)) / k.mcap * 1e4 END AS ins_net_bp_{w}")
    ssel = ([f"CASE WHEN s.day >= k.as_of - 7 THEN s.svr_{w} END AS svr_{w}" for w in sws]
            + ["CASE WHEN s.day >= k.as_of - 7 AND s.nz >= " + str(zmin) + " AND s.sz > 0 THEN (s.svr_5 - s.mz) / s.sz END AS svr_z"]
            if has_sv and 5 in sws else [f"CAST(NULL AS DOUBLE) AS svr_{w}" for w in sws] + ["CAST(NULL AS DOUBLE) AS svr_z"])
    hws = [int(w) for w in (recipe.get("headlines") or {}).get("windows") or []]
    h_start = con.execute("SELECT CAST(min(published) AS DATE) FROM headlines").fetchone()[0]
    hexprs = [f"count(DISTINCT h.id) FILTER (WHERE CAST(h.published AS DATE) >= k.as_of - {w}) AS news_n_{w}, "
              f"sum(h.tone) FILTER (WHERE CAST(h.published AS DATE) >= k.as_of - {w}) AS news_tone_{w}" for w in hws]
    hsel = []
    for w in hws:
        covered = f"k.as_of - {w} >= DATE '{h_start.isoformat()}'" if h_start else "FALSE"
        hsel += [f"CASE WHEN {covered} THEN coalesce(hw.news_n_{w}, 0) END AS news_n_{w}",
                 f"CASE WHEN {covered} THEN coalesce(hw.news_tone_{w}, 0) END AS news_tone_{w}"]
    h_cte = (f""", hw AS (SELECT k.as_of, k.symbol, {', '.join(hexprs)} FROM k
                JOIN headline_symbols hs ON hs.symbol = k.symbol JOIN headlines h ON h.id = hs.id
                AND CAST(h.published AS DATE) < k.as_of AND CAST(h.published AS DATE) >= k.as_of - {max(hws)} GROUP BY 1, 2)"""
             if hws else "")
    h_join = "LEFT JOIN hw USING (as_of, symbol)" if hws else ""
    sv_cte = (f""", svd AS (SELECT tkey, day, {', '.join(sexprs)},
                    avg(short_vol / NULLIF(total_vol, 0)) OVER ({zwin}) AS mz,
                    stddev_samp(short_vol / NULLIF(total_vol, 0)) OVER ({zwin}) AS sz,
                    count(total_vol) OVER ({zwin}) AS nz
                FROM short_volume WHERE total_vol > 0)""" if has_sv else "")
    sv_join = "ASOF LEFT JOIN svd s ON k.tkey = s.tkey AND k.as_of > s.day" if has_sv else ""
    con.execute(f"""
        CREATE OR REPLACE TABLE features AS
        WITH k AS (SELECT keys.as_of, keys.symbol, keys.mcap, keys.tkey, m.cik FROM keys LEFT JOIN symbol_map m USING (symbol)),
        fa AS (SELECT DISTINCT f.cik, f.accession, f.filed, ff.family FROM filings f JOIN form_family ff USING (form)),
        fw AS (SELECT k.as_of, k.symbol, {', '.join(fexprs)} FROM k JOIN fa ON fa.cik = k.cik
               AND fa.filed < k.as_of AND fa.filed >= k.as_of - {max_fw} GROUP BY 1, 2),
        iw AS (SELECT k.as_of, k.symbol, {', '.join(iexprs)} FROM k JOIN insider_tx t ON t.issuer_cik = k.cik
               AND t.filed < k.as_of AND t.filed >= k.as_of - {max(iws)} GROUP BY 1, 2){sv_cte}{h_cte},
        x AS (SELECT k.as_of, k.symbol, k.cik, {', '.join(fsel + isel + ssel + hsel)}
              FROM k LEFT JOIN fw USING (as_of, symbol) LEFT JOIN iw USING (as_of, symbol) {h_join} {sv_join})
        SELECT x.*, svr_5 - median(svr_5) OVER (PARTITION BY as_of) AS svr_5_rel FROM x""")
    n, mapped = con.execute("SELECT count(*), count(cik) FROM features").fetchone()
    ids, ids_mapped = con.execute("SELECT count(*), count(cik) FROM symbol_map").fetchone()
    return {"rows": n, "rows_mapped": mapped, "ids": ids, "ids_mapped": ids_mapped,
            "filings_from": f_start.isoformat() if f_start else None,
            "insider_from": i_start.isoformat() if i_start else None,
            "insider_through": i_through.isoformat() if i_through else None}


# --- driver -------------------------------------------------------------------------------------------------------


SOURCES = ("tickers", "sec_index", "insider", "short_volume", "headlines")


def update(recipe: Mapping[str, Any] | None = None, *, sources: Iterable[str] | None = None, fetch: Fetch | None = None,
           today: date | None = None, form4: bool = False, max_form4: int | None = None,
           panel_store: str | Path | None = None, features: bool = True,
           refetch: Iterable[str] = ()) -> dict[str, Any]:
    """Fetch what is new from each source, then rebuild ``features`` on the panel store's days. ``refetch`` names
    sources (sec_index, insider, short_volume) whose fetch log is cleared first, so every period is read again."""
    from generic_utils.panel_store import default_store_path

    recipe = dict(recipe or load_recipe())
    fetch = fetch or http_fetch(recipe)
    today = today or datetime.now(timezone.utc).date()
    wanted = set(sources or SOURCES)
    con = connect(recipe)
    out: dict[str, Any] = {"store": store_path(recipe).as_posix()}
    try:
        for name in refetch:
            con.execute("DELETE FROM sources_log WHERE source = ?", [{"insider": "insider_set"}.get(name, name)])
        if "tickers" in wanted or not con.execute("SELECT count(*) FROM sec_tickers").fetchone()[0]:
            out["tickers"] = load_tickers(con, recipe, fetch)
        if "sec_index" in wanted:
            out["sec_index"] = load_sec_index(con, recipe, fetch, today)
        if "insider" in wanted:
            out["insider"] = load_insider_sets(con, recipe, fetch)
        if form4:
            out["form4"] = load_form4_recent(con, recipe, fetch, max_filings=max_form4)
        if "short_volume" in wanted:
            out["short_volume"] = load_short_volume(con, recipe, fetch, today)
        if "headlines" in wanted and recipe.get("headlines"):
            out["headlines"] = load_headlines(con, recipe, fetch)
        if features:
            out["features"] = build_features(con, recipe, panel_store or default_store_path())
        out["summary"] = summary(con)
    finally:
        con.close()
    return out


def summary(con: Any) -> dict[str, Any]:
    q = lambda sql: con.execute(sql).fetchone()  # noqa: E731
    f = q("SELECT count(*), min(filed), max(filed) FROM filings")
    i = q("SELECT count(*), min(filed), max(filed), count(*) FILTER (WHERE source = 'form4_xml') FROM insider_tx")
    s = q("SELECT count(*), count(DISTINCT day), min(day), max(day) FROM short_volume")
    hd = q("SELECT count(*), min(published), max(published) FROM headlines")
    return {"filings": {"rows": f[0], "from": str(f[1]), "to": str(f[2])},
            "insider_tx": {"rows": i[0], "from": str(i[1]), "to": str(i[2]), "from_xml": i[3],
                           "through": str(insider_through(con))},
            "short_volume": {"rows": s[0], "days": s[1], "from": str(s[2]), "to": str(s[3])},
            "headlines": {"rows": hd[0], "from": str(hd[1]), "to": str(hd[2])}}


def summary_line(out: Mapping[str, Any]) -> str:
    s = out.get("summary") or {}
    f, i, v = s.get("filings") or {}, s.get("insider_tx") or {}, s.get("short_volume") or {}
    feat = out.get("features") or {}
    parts = [f"filings={f.get('rows')} {f.get('from')}..{f.get('to')}",
             f"insider_tx={i.get('rows')} through {i.get('through')} (form4 xml {i.get('from_xml')})",
             f"short_volume days={v.get('days')} {v.get('from')}..{v.get('to')}",
             f"headlines={(s.get('headlines') or {}).get('rows')} from {(s.get('headlines') or {}).get('from')}"]
    if feat:
        parts.append(f"features rows={feat.get('rows')} mapped={feat.get('rows_mapped')} ids={feat.get('ids_mapped')}/{feat.get('ids')}")
    if out.get("form4"):
        parts.append(f"form4 {out['form4']}")
    return "outside flow: " + " | ".join(parts)


def outside_flow_local_main() -> dict[str, Any]:
    """Edit here, then run with no arguments."""
    # ===== edit params here =====
    form4 = False  # read Form 4 documents past the newest insider data set (up to max_per_run per call)
    # ===== end params =====
    out = update(form4=form4)
    print(summary_line(out))
    return out


if __name__ == "__main__":
    outside_flow_local_main()
