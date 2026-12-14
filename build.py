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
<header class="top"><a class="brand" href="{up or './'}">{SITE_NAME}</a><span class="tag">{TAGLINE}</span></header>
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
                                  .replace('href="assets/', f'href="{SITE_URL}/assets/').replace('<a class="brand" href="./">', f'<a class="brand" href="{SITE_URL}/">'),
                                  encoding="utf-8")

    urls = [f"<url><loc>{SITE_URL}/</loc><lastmod>{posts[0]['updated'].date().isoformat()}</lastmod></url>"]
    urls += [f"<url><loc>{SITE_URL}/{p['path']}</loc><lastmod>{p['updated'].date().isoformat()}</lastmod></url>" for p in posts]
    (OUT / "sitemap.xml").write_text('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
                                     + "\n".join(urls) + "\n</urlset>\n", encoding="utf-8")
    (OUT / "robots.txt").write_text(f"User-agent: *\nAllow: /\nSitemap: {SITE_URL}/sitemap.xml\n", encoding="utf-8")
    print(f"built {len(posts)} posts -> {OUT}")


if __name__ == "__main__":
    build()
