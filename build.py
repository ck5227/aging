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
            first = re.search(r"<p>(.*?)</p>", body, re.S)
            excerpt = text_of(first.group(1) if first else body)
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
PM_DAYS, PM_MAX = 30, 10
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
    """每個主題抓最近 PM_DAYS 天新進 PubMed 的研究；同一篇只出現在第一個符合的主題。"""
    seen, groups = set(), []
    for name, query, need_age in PM_TOPICS:
        term = f"{query} AND {PM_AGE} AND {PM_DESIGN} {PM_NOT}" if need_age else f"{query} AND {PM_DESIGN} {PM_NOT}"
        ids = eutils("esearch.fcgi", {"db": "pubmed", "term": term, "reldate": PM_DAYS, "datetype": "edat", "retmax": PM_MAX * 3})["esearchresult"]["idlist"]
        ids = [i for i in ids if i not in seen]
        rows = []
        if ids:
            res = eutils("esummary.fcgi", {"db": "pubmed", "id": ",".join(ids)})["result"]
            for i in ids:
                x = res.get(i) or {}
                types = set(x.get("pubtype") or [])
                title = (x.get("title") or "").strip()
                if not title or types & SKIP_TYPES:
                    continue
                low = title.lower()
                kind = next((zh for en, zh in PM_TYPES if en in types), None)
                if not kind:
                    kind = ("統合分析" if "meta-analysis" in low else "系統性回顧" if "systematic review" in low
                            else "隨機對照試驗" if "randomi" in low else "世代研究" if "cohort" in low else "研究")
                rows.append({"pmid": i, "title": title, "journal": x.get("source") or "", "kind": kind,
                             "date": (x.get("sortpubdate") or "")[:10].replace("/", "-")})
                seen.add(i)
                if len(rows) >= PM_MAX:
                    break
        groups.append((name, rows))
    return groups


MODELS_URL = "https://models.github.ai/inference/chat/completions"
MODELS_NAME = os.environ.get("MODELS_NAME") or "openai/gpt-4o-mini"
TR_PROMPT = ("你是醫學期刊編輯。把每個英文研究篇名翻成台灣用語的繁體中文：忠實、不增刪、不加評論，"
             "醫學名詞用台灣臨床慣用譯名，試驗名稱縮寫與藥名可保留英文。只輸出 JSON 物件：鍵為輸入的編號，值為譯名。")


def translate_titles(groups):
    """把篇名翻成繁體中文。已翻過的沿用線上的 titles.json；翻譯失敗時該篇只顯示英文。"""
    cache = {}
    try:
        req = urllib.request.Request(f"{SITE_URL}/latest/titles.json", headers={"User-Agent": "aging-site-build"})
        with urllib.request.urlopen(req, timeout=30) as r:
            cache = {k: v for k, v in json.load(r).items() if isinstance(v, str)}
    except Exception as err:
        print("沒有可沿用的譯名快取：", err)
    rows = [r for _, rs in groups for r in rs]
    todo = [r for r in rows if r["pmid"] not in cache]
    token = os.environ.get("MODELS_TOKEN")
    if todo and not token:
        print(f"未設定 MODELS_TOKEN，{len(todo)} 篇維持英文")
    elif todo:
        for i in range(0, len(todo), 10):
            batch = todo[i:i + 10]
            body = {"model": MODELS_NAME, "temperature": 0, "response_format": {"type": "json_object"},
                    "messages": [{"role": "system", "content": TR_PROMPT},
                                 {"role": "user", "content": json.dumps({r["pmid"]: r["title"] for r in batch}, ensure_ascii=False)}]}
            try:
                req = urllib.request.Request(MODELS_URL, data=json.dumps(body).encode("utf-8"),
                                             headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json",
                                                      "Accept": "application/vnd.github+json", "User-Agent": "aging-site-build"})
                with urllib.request.urlopen(req, timeout=120) as r:
                    raw = r.read().decode("utf-8", "replace")
                try:
                    out = json.loads(json.loads(raw)["choices"][0]["message"]["content"])
                except Exception:
                    print("翻譯服務回應無法解析：", r.status, r.headers.get("Content-Type"), raw[:300])
                    raise
                for r in batch:
                    zh = out.get(r["pmid"])
                    if isinstance(zh, str) and zh.strip() and re.search(r"[一-鿿]", zh):
                        cache[r["pmid"]] = zh.strip()
            except Exception as err:
                detail = err.read()[:300].decode("utf-8", "replace") if hasattr(err, "read") else ""
                print("翻譯失敗：", err, detail)
    for r in rows:
        r["zh"] = cache.get(r["pmid"])
    print(f"譯名：{sum(1 for r in rows if r['zh'])}/{len(rows)}")
    return {r["pmid"]: r["zh"] for r in rows if r["zh"]}


def latest_html(groups, now):
    e = html.escape
    parts = [f"""<section class="intro"><h1>最新研究</h1>
<p>PubMed 最近 {PM_DAYS} 天新收錄、與抗老生活習慣有關的人體研究（隨機對照試驗、系統性回顧、統合分析、世代研究）。清單由程式每天自動檢索，<b>未經作者逐篇閱讀或核對</b>；中文篇名是 AI 機器翻譯，未經人工校對，以下方英文原文為準。研究品質不一，請點進 PubMed 看摘要與全文再判斷。經過核對與解讀的內容請看<a href="../">文章</a>。</p>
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
            f'<span class="meta"><b>{r["kind"]}</b>・<span lang="en">{e(r["journal"])}</span>・{r["date"]}・PMID {r["pmid"]}</span></li>'
            for r in rows) + "</ul>")
    return "\n".join(parts)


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

    items = []
    for i, p in enumerate(posts):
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
<span class="x">{html.escape(p['excerpt'])}</span></a></li>""")

    home = f"""<section class="intro"><h1>{TAGLINE}</h1><p>{INTRO}</p></section>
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
    titles = translate_titles(groups) if groups else {}
    (OUT / "latest" / "titles.json").write_text(json.dumps(titles, ensure_ascii=False, indent=0), encoding="utf-8")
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
