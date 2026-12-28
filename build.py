"""抗老實證筆記：從 Blogger 公開資訊提供產生靜態網站。

用法：python build.py            （輸出到 _site/）
環境變數 SITE_URL 可覆寫網站網址（結尾不加斜線）。
文章來源是 Blogger 網誌的公開 feed；發文流程不變，這裡只負責把文章排成網站。
"""
import html
import json
import os
import re
import shutil
import sys
import urllib.request
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path

BLOG_ID = "8964178216111099726"
FEED = f"https://www.blogger.com/feeds/{BLOG_ID}/posts/default?alt=json&max-results=150"
SITE_URL = (os.environ.get("SITE_URL") or "https://aging.tox.tw").rstrip("/")
SITE_NAME = "抗老實證筆記"
TAGLINE = "年紀會變，活力可以練。"
INTRO = "每篇從一個生活問題出發，對讀一篇經典人體研究與一篇較新的人體研究，寫清楚數據、限制，以及哪些還不能下結論。"
TAIPEI = timezone(timedelta(hours=8))
ROOT = Path(__file__).parent
OUT = ROOT / "_site"

ALLOWED = {"p", "h2", "h3", "h4", "ul", "ol", "li", "a", "strong", "b", "em", "i",
           "br", "blockquote", "img", "table", "thead", "tbody", "tr", "th", "td",
           "sup", "sub", "figure", "figcaption", "hr"}
VOID = {"br", "img", "hr"}
DROP_CONTENT = {"script", "style", "iframe", "object", "embed", "form"}


class Clean(HTMLParser):
    """只留下排版需要的標籤，連結與圖片只接受 http(s)。"""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out, self.skip = [], 0

    def handle_starttag(self, tag, attrs):
        if tag in DROP_CONTENT:
            self.skip += 1
            return
        if self.skip or tag not in ALLOWED:
            return
        a = dict(attrs)
        extra = ""
        if tag == "a":
            href = (a.get("href") or "").strip()
            if href.startswith(("http://", "https://")):
                extra = f' href="{html.escape(href, quote=True)}" target="_blank" rel="noopener"'
        elif tag == "img":
            src = (a.get("src") or "").strip()
            if not src.startswith(("http://", "https://")):
                return
            extra = f' src="{html.escape(src, quote=True)}" alt="{html.escape(a.get("alt") or "", quote=True)}" loading="lazy"'
        self.out.append(f"<{tag}{extra}>")

    def handle_endtag(self, tag):
        if tag in DROP_CONTENT:
            self.skip = max(0, self.skip - 1)
            return
        if not self.skip and tag in ALLOWED and tag not in VOID:
            self.out.append(f"</{tag}>")

    def handle_data(self, data):
        if not self.skip:
            self.out.append(html.escape(data.replace("\xa0", " "), quote=False))


def clean(raw):
    p = Clean()
    p.feed(raw)
    p.close()
    return "".join(p.out)


def text_of(fragment):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", fragment))).strip()


def fetch_posts():
    posts, start = [], 1
    while True:
        req = urllib.request.Request(f"{FEED}&start-index={start}", headers={"User-Agent": "aging-site-build"})
        with urllib.request.urlopen(req, timeout=60) as r:
            feed = json.load(r)["feed"]
        entries = feed.get("entry", [])
        for e in entries:
            alt = next(l["href"] for l in e["link"] if l["rel"] == "alternate")
            m = re.search(r"/(\d{4})/(\d{2})/([^/]+)\.html$", alt)
            if not m:
                continue
            body = clean(e["content"]["$t"])
            # 新版文章開頭會先放一行站名標語，頁首已經有了，不重複顯示
            body = re.sub(r"^\s*<p>\s*" + re.escape(TAGLINE) + r"\s*</p>\s*", "", body)
            # 摘要取第一段有內容的文字；開頭若只是站名標語（新版文章會先放一行標語）就跳過
            paras = [text_of(x) for x in re.findall(r"<p>(.*?)</p>", body, re.S)]
            paras = [x for x in paras if len(x) >= 15 and x.strip() != TAGLINE]
            excerpt = paras[0] if paras else text_of(body)
            if len(excerpt) > 90:
                excerpt = excerpt[:88].rstrip() + "…"
            posts.append({
                "title": e["title"]["$t"].strip(),
                "path": f"{m.group(1)}/{m.group(2)}/{m.group(3)}.html",
                "published": datetime.fromisoformat(e["published"]["$t"]).astimezone(TAIPEI),
                "updated": datetime.fromisoformat(e["updated"]["$t"]).astimezone(TAIPEI),
                "body": body,
                "excerpt": excerpt,
                "pmids": sorted(set(re.findall(r"pubmed\.ncbi\.nlm\.nih\.gov/(\d+)", body))),
            })
        if len(entries) < 150:
            break
        start += 150
    posts.sort(key=lambda p: p["published"], reverse=True)
    return posts


EUTILS = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/"
PM_DAYS, PM_MAX = 30, 8
PM_AGE = '("older adults"[tiab] OR "older people"[tiab] OR aging[ti] OR ageing[ti] OR elderly[tiab] OR "middle-aged"[tiab] OR longevity[tiab])'
PM_DESIGN = ('(randomized controlled trial[pt] OR meta-analysis[pt] OR systematic review[pt] OR randomized[ti] OR randomised[ti] '
             'OR "meta-analysis"[ti] OR "systematic review"[ti] OR "cohort study"[ti])')
PM_NOT = ('NOT (mice[tiab] OR mouse[tiab] OR rats[tiab] OR murine[tiab] OR "in vitro"[tiab] OR protocol[ti] OR correction[ti] '
          'OR retracted publication[pt] OR published erratum[pt] OR comment[pt] OR letter[pt] OR editorial[pt])')
PM_TOPICS = [
    ("運動", '(exercise[ti] OR "physical activity"[ti] OR "resistance training"[ti] OR walking[ti] OR "strength training"[ti])', True),
    ("營養", '(diet[ti] OR dietary[ti] OR protein[ti] OR nutrition[ti] OR supplementation[ti] OR "vitamin D"[ti] OR "omega-3"[ti])', True),
    ("睡眠", '(sleep[ti] OR insomnia[ti] OR napping[ti])', True),
    ("皮膚", '("skin aging"[tiab] OR "skin ageing"[tiab] OR photoaging[tiab] OR photoageing[tiab] OR sunscreen[ti] OR wrinkles[tiab])', False),
    ("日常活力", '(frailty[ti] OR "healthy aging"[ti] OR "healthy ageing"[ti] OR healthspan[tiab] OR "biological age"[tiab] '
                 'OR "epigenetic age"[tiab] OR fatigue[ti] OR sarcopenia[ti])', True),
]
PM_TYPES = [("Meta-Analysis", "統合分析"), ("Network Meta-Analysis", "統合分析"), ("Systematic Review", "系統性回顧"),
            ("Randomized Controlled Trial", "隨機對照試驗"), ("Clinical Trial", "臨床試驗"), ("Observational Study", "觀察性研究"),
            ("Review", "回顧")]
PM_SCORE = {"統合分析": 3, "系統性回顧": 3, "隨機對照試驗": 3, "臨床試驗": 1, "世代研究": 1, "觀察性研究": 1}
# 篇名出現這些字，多半是特定疾病族群、預測模型或方法學研究，和一般人的日常抗老關係較遠
PM_OFF = re.compile(r"predict|validat|\bmodel|machine learning|artificial intelligence|nomogram|\bindex\b|\bscores?\b|biomarker|"
                    r"hospitali[sz]ed|inpatient|intensive care|\bicu\b|\bburn|copd|pulmonary|cancer|tumou?r|stroke|dialysis|kidney disease|"
                    r"heart failure|surg|operative|laser|injection|filler|parkinson|covid|\bhiv\b|pilot|feasibility|scoping|"
                    r"bibliometric|polymorphism|mendelian|umbrella|institutionali[sz]ed|nursing home", re.I)
SKIP_TYPES = {"Published Erratum", "Comment", "Letter", "Editorial", "Retracted Publication", "Retraction of Publication"}


def eutils(endpoint, params):
    import time
    import urllib.parse
    params = dict(params, retmode="json", tool="aging-site-build")
    req = urllib.request.Request(EUTILS + endpoint + "?" + urllib.parse.urlencode(params), headers={"User-Agent": "aging-site-build"})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                data = json.load(r)
            time.sleep(0.5)
            return data
        except Exception:
            if attempt == 2:
                raise
            time.sleep(3)


def fetch_pubmed():
    """每個主題抓最近 PM_DAYS 天新進 PubMed 的研究，依研究設計與切題程度排序後取前 PM_MAX 篇；同一篇只出現在第一個符合的主題。"""
    seen, groups = set(), []
    for name, query, need_age in PM_TOPICS:
        term = f"{query} AND {PM_AGE} AND {PM_DESIGN} {PM_NOT}" if need_age else f"{query} AND {PM_DESIGN} {PM_NOT}"
        ids = eutils("esearch.fcgi", {"db": "pubmed", "term": term, "reldate": PM_DAYS, "datetype": "edat", "retmax": 60})["esearchresult"]["idlist"]
        ids = [i for i in ids if i not in seen]
        rows = []
        if ids:
            res = eutils("esummary.fcgi", {"db": "pubmed", "id": ",".join(ids)})["result"]
            for n, i in enumerate(ids):
                x = res.get(i) or {}
                types = set(x.get("pubtype") or [])
                title = (x.get("title") or "").strip()
                if not title or types & SKIP_TYPES:
                    continue
                low = title.lower()
                kind = ("統合分析" if "meta-analy" in low else "系統性回顧" if "systematic review" in low else None)
                kind = kind or next((zh for en, zh in PM_TYPES if en in types), None)
                if not kind:
                    kind = "隨機對照試驗" if "randomi" in low else "世代研究" if "cohort" in low else "研究"
                score = PM_SCORE.get(kind, 0) - (3 if PM_OFF.search(title) else 0)
                if score < 1:
                    continue
                rows.append({"pmid": i, "title": title, "journal": x.get("source") or "", "kind": kind, "score": score, "n": n,
                             "date": (x.get("sortpubdate") or "")[:10].replace("/", "-")})
        rows.sort(key=lambda r: (-r["score"], r["n"]))
        rows = rows[:PM_MAX]
        seen.update(r["pmid"] for r in rows)
        groups.append((name, rows))
    return groups


TITLES = ROOT / "titles.json"
SUMMARIES = ROOT / "summaries.json"


def translate_titles(groups):
    """套用 repo 內 titles.json 的中文譯名（由 tools/translate_titles.py 產生）；沒有譯名的維持英文。"""
    try:
        cache = json.loads(TITLES.read_text(encoding="utf-8"))
    except Exception:
        cache = {}
    rows = [r for _, rs in groups for r in rs]
    for r in rows:
        zh = cache.get(r["pmid"])
        r["zh"] = zh if isinstance(zh, str) and zh.strip() else None
    try:
        sums = json.loads(SUMMARIES.read_text(encoding="utf-8"))
    except Exception:
        sums = {}
    for r in rows:
        x = sums.get(r["pmid"])
        r["sum"] = x if isinstance(x, str) and x.strip() else None
    print(f"譯名：{sum(1 for r in rows if r['zh'])}/{len(rows)}，結論：{sum(1 for r in rows if r['sum'])}/{len(rows)}")


def latest_html(groups, now):
    e = html.escape
    parts = [f"""<section class="intro"><h1>最新研究</h1>
<p>PubMed 最近 {PM_DAYS} 天新收錄、與抗老生活習慣有關的人體研究（隨機對照試驗、系統性回顧、統合分析、世代研究）。清單由程式每天自動檢索，<b>未經作者逐篇閱讀或核對</b>；中文篇名與每篇下方的一句結論是 AI 依 PubMed 摘要翻譯、整理的；每句結論另由第二個 AI 模型獨立比對摘要，沒通過的不顯示。兩者都未經人工校對，以英文原文為準。研究品質不一，請點進 PubMed 看摘要與全文再判斷。經過核對與解讀的內容請看<a href="../">文章</a>。</p>
<p class="stamp">更新：{now.year} 年 {now.month} 月 {now.day} 日 {now:%H:%M}（台北時間）</p></section>"""]
    if groups is None:
        parts.append('<p>這次更新時無法連上 PubMed，清單暫時無法顯示，下次自動更新時會再試。</p>')
        return "\n".join(parts)
    parts.append('<nav class="chips">' + "".join(f'<a href="#t{n}">{e(name)}</a>' for n, (name, _) in enumerate(groups)) + "</nav>")
    for n, (name, rows) in enumerate(groups):
        parts.append(f'<h2 id="t{n}">{e(name)}</h2>')
        if not rows:
            parts.append('<p class="none">最近沒有符合條件的新研究。</p>')
            continue
        parts.append('<ul class="papers">' + "".join(
            f'<li><a href="https://pubmed.ncbi.nlm.nih.gov/{r["pmid"]}/" target="_blank" rel="noopener"'
            + (f'>{e(r["zh"])}</a><span class="orig" lang="en">{e(r["title"])}</span>' if r.get("zh") else f' lang="en">{e(r["title"])}</a>') +
            (f'<span class="sum">{e(r["sum"])}</span>' if r.get("sum") else "") +
            f'<span class="meta"><b>{r["kind"]}</b>・<span lang="en">{e(r["journal"])}</span>・{r["date"]}・PMID {r["pmid"]}</span></li>'
            for r in rows) + "</ul>")
    return "\n".join(parts)


_ONES = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split()
_TENS = "twenty thirty forty fifty sixty seventy eighty ninety".split()
_WORD = {w: i for i, w in enumerate(_ONES)}
_WORD.update({t: 20 + 10 * i for i, t in enumerate(_TENS)})


def numbers(text):
    """文字裡出現的數字集合（字串）；英文寫成單字的數字（seventy-four、one hundred and five）也算進去，供防呆比對用。"""
    found = set(re.findall(r"\d+(?:\.\d+)?", text.replace(",", "")))
    total = part = None
    for w in re.findall(r"[a-z]+|[^a-z]+", text.lower()):
        if w in _WORD:
            part = (part or 0) + _WORD[w]
        elif w == "hundred" and part:
            total, part = (total or 0) + part * 100, None
        elif w == "and" and total is not None and part is None:
            continue
        elif w.strip(" -") == "" and (part is not None or total is not None):
            continue
        else:
            if part is not None or total is not None:
                found.add(str((total or 0) + (part or 0)))
                if total and part:
                    found.add(str(part))
            total = part = None
    if part is not None or total is not None:
        found.add(str((total or 0) + (part or 0)))
    return found


HIGHLIGHTS = ROOT / "highlights.json"


def load_highlights():
    try:
        return json.loads(HIGHLIGHTS.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def verdict_html(h):
    n = max(0, min(4, int(h.get("stars", 0))))
    subj = f'<span class="subj">{html.escape(h["subject"])}</span>' if h.get("subject") else ""
    return (f'{subj}<span class="verdict">{html.escape(h["verdict"])}</span>'
            f'<span class="stars" aria-label="可信度 {n} 顆星，最多 4 顆">{"★" * n}{"☆" * (4 - n)}</span>')


def highlight_box(h):
    e = html.escape
    y, m, d = h["checked"].split("-")
    cav = "".join(f"<li>{e(c)}</li>" for c in h.get("caveats", []))
    sr = h.get("sr") or {}
    srs = ""
    if sr.get("items"):
        lis = "".join(f'<li>{e(i["says"])}（{int(i["year"])} 年，<a href="https://pubmed.ncbi.nlm.nih.gov/{e(i["pmid"])}/" rel="noopener">PMID {e(i["pmid"])}</a>）</li>'
                      for i in sr["items"])
        tail = f'<p class="sn">和本文判決{e(sr["agree"])}。{e(sr.get("note", ""))}</p>' if sr.get("agree") else ""
        srs = f'<p><b>較新的統合分析怎麼說</b></p><ul>{lis}</ul>{tail}'
        if h.get("adjusted"):
            srs += f'<p class="sn adj">{e(h["adjusted"])}</p>'
    src = "AI 對照原始論文查核"
    if h.get("auto"):
        src = "AI 自動對照 PubMed 摘要與開放全文查核" if h.get("fulltext") else "AI 自動對照 PubMed 摘要查核"
    if h.get("verified"):
        src += "，另由第二個 AI 模型獨立複查"
    return f"""<aside class="key" aria-label="重點">
<p class="v">{verdict_html(h)}</p>
<p class="pt">{e(h["point"])}</p>
<p><b>你可以這樣做</b>{e(h["todo"])}</p>
<p><b>要保留的地方</b></p><ul>{cav}</ul>
{srs}
<details class="ck"><summary>查核紀錄（{int(y)} 年 {int(m)} 月 {int(d)} 日，{src}，未經醫師逐篇簽核）</summary><p>{e(h["check"])}</p>
<p>判決看「有沒有用」，星星看「這個結論有多可靠」，最多 4 顆。</p></details>
</aside>"""


def page(title, description, canonical, body, depth, jsonld=None, og_type="website"):
    up = "../" * depth
    e = html.escape
    ld = f'\n<script type="application/ld+json">{json.dumps(jsonld, ensure_ascii=False)}</script>' if jsonld else ""
    return f"""<!doctype html>
<html lang="zh-Hant-TW">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{e(title)}</title>
<meta name="description" content="{e(description, quote=True)}">
<link rel="canonical" href="{canonical}">
<meta property="og:type" content="{og_type}">
<meta property="og:site_name" content="{SITE_NAME}">
<meta property="og:title" content="{e(title, quote=True)}">
<meta property="og:description" content="{e(description, quote=True)}">
<meta property="og:url" content="{canonical}">
<meta property="og:locale" content="zh_TW">
<meta property="og:image" content="{SITE_URL}/assets/og.png">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta name="twitter:card" content="summary_large_image">
<link rel="icon" href="{up}assets/favicon.svg" type="image/svg+xml">
<link rel="stylesheet" href="{up}assets/style.css">{ld}
</head>
<body>
<header class="top"><a class="brand" href="{up or './'}">{SITE_NAME}</a><span class="tag">{TAGLINE}</span>
<nav class="menu"><a href="{up or './'}">文章</a><a href="{up}latest/">最新研究</a></nav></header>
<main>
{body}
</main>
<footer>
<p>本站內容為研究導讀與衛教資訊，不能取代個人化的醫療診斷與治療；有健康疑慮請諮詢您的醫師。</p>
<p>作者其他網站：<a href="https://brain.tox.tw/">抗失智</a>・<a href="https://tox.tw/">臨床毒物學精要 ToxWeb</a>・<a href="https://www.youtube.com/@ck5227">YouTube 短片</a></p>
</footer>
</body>
</html>
"""


def build():
    posts = fetch_posts()
    if not posts:
        sys.exit("feed 沒有任何文章，停止建置（保留線上舊版）")
    if OUT.exists():
        shutil.rmtree(OUT)
    shutil.copytree(ROOT / "assets", OUT / "assets")
    (OUT / ".nojekyll").write_text("", encoding="utf-8")

    hl = load_highlights()
    items = []
    for i, p in enumerate(posts):
        h = hl.get(p["path"])
        url = f"{SITE_URL}/{p['path']}"
        d = p["published"]
        nav = []
        if i + 1 < len(posts):
            nav.append(f'<a href="../../{posts[i+1]["path"]}">← {html.escape(posts[i+1]["title"])}</a>')
        if i > 0:
            nav.append(f'<a class="next" href="../../{posts[i-1]["path"]}">{html.escape(posts[i-1]["title"])} →</a>')
        body = f"""<article>
<p class="date"><time datetime="{d.date().isoformat()}">{d.year} 年 {d.month} 月 {d.day} 日</time></p>
<h1>{html.escape(p['title'])}</h1>
{highlight_box(h) if h else ''}
{p['body']}
</article>
<nav class="pager">{''.join(nav)}</nav>
<p class="back"><a href="../../">所有文章</a></p>"""
        ld = {"@context": "https://schema.org", "@type": "Article", "headline": p["title"],
              "datePublished": p["published"].isoformat(), "dateModified": p["updated"].isoformat(),
              "inLanguage": "zh-Hant-TW", "mainEntityOfPage": url,
              "publisher": {"@type": "Organization", "name": SITE_NAME, "url": SITE_URL + "/"},
              "citation": [f"https://pubmed.ncbi.nlm.nih.gov/{x}/" for x in p["pmids"]]}
        f = OUT / p["path"]
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(page(f"{p['title']}｜{SITE_NAME}", p["excerpt"], url, body, 2, ld, "article"), encoding="utf-8")
        items.append(f"""<li><a href="{p['path']}"><span class="date">{d.year}.{d.month:02d}.{d.day:02d}</span>
<span class="t">{html.escape(p['title'])}</span>
{'<span class="v">' + verdict_html(h) + '</span>' if h else ''}<span class="x">{html.escape(h['point'] if h else p['excerpt'])}</span></a></li>""")

    groups = []
    for v in ["有幫助", "好像有幫助", "還不確定", "沒有幫助", "可能有害"]:
        links = []
        for p in posts:
            h = hl.get(p["path"])
            if h and h.get("subject") and h["verdict"] == v:
                n = max(0, min(4, int(h.get("stars", 0))))
                links.append(f'<a href="{p["path"]}">{html.escape(h["subject"])}<span class="stars" aria-label="可信度 {n} 顆星">{"★" * n}{"☆" * (4 - n)}</span></a>')
        if links:
            groups.append(f'<div><h3>{v}</h3>{"".join(links)}</div>')
    overview = (f'<section class="overview" aria-label="判決總覽"><h2>一眼看判決</h2>{"".join(groups)}'
                '<p class="ck">判決看「有沒有用」，星星看「這個結論有多可靠」，最多 4 顆。AI 對照原始論文整理，未經醫師逐篇簽核。</p></section>') if groups else ""
    home = f"""<section class="intro"><h1>{TAGLINE}</h1><p>{INTRO}</p></section>
{overview}
<ul class="posts">
{chr(10).join(items)}
</ul>"""
    ld = {"@context": "https://schema.org", "@type": "WebSite", "name": SITE_NAME, "url": SITE_URL + "/", "inLanguage": "zh-Hant-TW"}
    (OUT / "index.html").write_text(page(f"{SITE_NAME}｜{TAGLINE}", INTRO, SITE_URL + "/", home, 0, ld), encoding="utf-8")
    (OUT / "404.html").write_text(page(f"找不到頁面｜{SITE_NAME}", "找不到這個頁面。", SITE_URL + "/",
                                       f'<section class="intro"><h1>找不到這個頁面</h1><p><a href="{SITE_URL}/">回到所有文章</a></p></section>', 0)
                                  .replace('href="assets/', f'href="{SITE_URL}/assets/').replace('href="./"', f'href="{SITE_URL}/"').replace('href="latest/"', f'href="{SITE_URL}/latest/"'),
                                  encoding="utf-8")

    now = datetime.now(TAIPEI)
    try:
        groups = fetch_pubmed()
    except Exception as err:  # PubMed 連不上時不讓整站建置失敗
        print("PubMed 檢索失敗：", err)
        groups = None
    (OUT / "latest").mkdir(exist_ok=True)
    if groups:
        translate_titles(groups)
    (OUT / "latest" / "index.html").write_text(
        page(f"最新研究｜{SITE_NAME}", f"PubMed 最近 {PM_DAYS} 天新收錄的抗老相關人體研究清單，每天自動更新。",
             f"{SITE_URL}/latest/", latest_html(groups, now), 1), encoding="utf-8")

    urls = [f"<url><loc>{SITE_URL}/</loc><lastmod>{posts[0]['updated'].date().isoformat()}</lastmod></url>"]
    urls.append(f"<url><loc>{SITE_URL}/latest/</loc><lastmod>{now.date().isoformat()}</lastmod></url>")
    urls += [f"<url><loc>{SITE_URL}/{p['path']}</loc><lastmod>{p['updated'].date().isoformat()}</lastmod></url>" for p in posts]
    (OUT / "sitemap.xml").write_text('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
                                     + "\n".join(urls) + "\n</urlset>\n", encoding="utf-8")
    (OUT / "robots.txt").write_text(f"User-agent: *\nAllow: /\nSitemap: {SITE_URL}/sitemap.xml\n", encoding="utf-8")
    print(f"built {len(posts)} posts -> {OUT}")


if __name__ == "__main__":
    build()
