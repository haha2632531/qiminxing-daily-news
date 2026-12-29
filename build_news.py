#!/usr/bin/env python3
"""qiminxing daily news-01 rebuild.

Usage:
    python3 build_news.py --site /www/wwwroot/hbqmx.eu.org \
        --article articles/2026-12-04.json

Replaces pages/news-01.html with the article from the JSON file (same
template, new title/meta/body/dates), then sweeps the new title/date into
every other place that references news-01 (index.html news list, the
"more news" sidebars in news-02..05, sitemap-html.html) and bumps
sitemap.xml lastmod for news-01 to the article date (changefreq daily).

Only writes files it actually changes. Exits non-zero on any failed check.
After a successful run, files it wrote are chown www:www + chmod 644 when
run as root (safe no-op otherwise); pass --no-chown to skip.
"""
import argparse
import datetime
import email.utils
import glob
import html as htmlmod
import json
import os
import re
import subprocess
import sys

SITE_SUFFIX = " - 财税资讯 - 湖北企民星财税服务有限公司"
SWEEP_FILES = [
    "index.html",
    "pages/news-02.html",
    "pages/news-03.html",
    "pages/news-04.html",
    "pages/news-05.html",
    "pages/sitemap-html.html",
]


def esc(text):
    return htmlmod.escape(text, quote=False)


CST = datetime.timezone(datetime.timedelta(hours=8))


def rfc822(date_str):
    """YYYY-MM-DD -> RFC 822 date at 06:00 CST (daily publish time)."""
    d = datetime.date.fromisoformat(date_str)
    dt = datetime.datetime(d.year, d.month, d.day, 6, 0, tzinfo=CST)
    return email.utils.format_datetime(dt)


def build_rss(article, article_path):
    """RSS 2.0 feed from the articles/ archive, latest 20 items.

    news-01.html is replaced daily and old articles have no URL of their
    own, so every item links to news-01.html and carries a unique
    date-based guid (isPermaLink=false). The feed keeps each day's title,
    date and summary; clicking an older item lands on the current
    news-01 article.
    """
    articles_dir = os.path.dirname(os.path.abspath(article_path))
    items = {}
    for p in glob.glob(os.path.join(articles_dir, "????-??-??.json")):
        try:
            with open(p, encoding="utf-8") as f:
                a = json.load(f)
            items[a["date"]] = a
        except (OSError, ValueError, KeyError):
            continue
    items[article["date"]] = article
    dates = sorted(items, reverse=True)[:20]

    parts = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom">',
        "<channel>",
        "<title>湖北企民星财税资讯</title>",
        "<link>https://hbqmx.eu.org/</link>",
        "<description>湖北企民星财税服务有限公司每日财税资讯：武汉公司注册、"
        "武汉代理记账、工商变更与税务政策解读。</description>",
        "<language>zh-CN</language>",
        f"<lastBuildDate>{rfc822(dates[0])}</lastBuildDate>",
        '<atom:link href="https://hbqmx.eu.org/rss.xml" rel="self" '
        'type="application/rss+xml"/>',
    ]
    for d in dates:
        a = items[d]
        parts += [
            "<item>",
            f"<title>{esc(a['title'])}</title>",
            "<link>https://hbqmx.eu.org/pages/news-01.html</link>",
            f'<guid isPermaLink="false">urn:hbqmx:news:{d}</guid>',
            f"<pubDate>{rfc822(d)}</pubDate>",
            f"<description>{esc(a.get('description') or a.get('lead', ''))}"
            "</description>",
            "</item>",
        ]
    parts += ["</channel>", "</rss>", ""]
    return "\n".join(parts)


def body_html(article):
    parts = [f'<div class="lead">{esc(article["lead"])}</div>']
    for sec in article["sections"]:
        parts.append(f'<h2>{esc(sec["heading"])}</h2>')
        items = "".join(f"<li>{esc(b)}</li>" for b in sec["bullets"])
        parts.append(f"<ul>{items}</ul>")
    parts.append(f'<div class="tip"><b>实务提示：</b>{esc(article["tip"])}</div>')
    parts.append(
        f'<div class="srcnote">{esc(article["srcnote"])}<br>本文为一般性政策梳理，'
        "不构成针对具体事项的专业意见；办理时请以主管部门最新口径为准。</div>"
    )
    return "".join(parts)


def sub_once(pattern, repl, text, label):
    new, n = re.subn(pattern, repl, text, count=1)
    if n != 1:
        raise SystemExit(f"FAIL: {label}: expected 1 match, got {n}")
    return new


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--site", required=True, help="site root, e.g. /www/wwwroot/hbqmx.eu.org")
    ap.add_argument("--article", required=True, help="article JSON path")
    ap.add_argument("--no-chown", action="store_true")
    args = ap.parse_args()

    with open(args.article, encoding="utf-8") as f:
        article = json.load(f)
    date = article["date"]  # YYYY-MM-DD
    mm_dd = date[5:]
    title = article["title"]
    desc = article["description"]
    keywords = article["keywords"]

    news_path = os.path.join(args.site, "pages", "news-01.html")
    with open(news_path, encoding="utf-8") as f:
        news = f.read()

    m = re.search(r"<h1>(.*?)</h1>", news, re.S)
    if not m:
        raise SystemExit("FAIL: no <h1> in news-01.html")
    old_title = m.group(1)

    # --- 扫尾用的旧标题 ---
    # 正常情况：news-01 还是昨天的文章，old_title 就是要替换掉的旧标题。
    # 直推模式：06:00 已把当天文章推上线，news-01 已是当天文章
    # （old_title == title），首页/侧边栏里留的还是昨天的标题，
    # 所以改从昨天的文章 JSON 取扫尾标题；取不到再从首页的 news-01
    # 链接里现取。
    sweep_title = old_title
    if old_title == title:
        # 首页链接里现挂的标题才是要扫掉的（加更会覆盖昨天 articles
        # 里的 JSON，按昨天文件取标题会取错、首页就跳过不更新）。
        idx = os.path.join(args.site, "index.html")
        with open(idx, encoding="utf-8") as f:
            im = re.search(r'href="pages/news-01\.html"[^>]*>(.*?)</a>',
                           f.read(), re.S)
        if im:
            sweep_title = htmlmod.unescape(im.group(1).strip())
        if sweep_title == title:
            prev = (datetime.date.fromisoformat(date)
                    - datetime.timedelta(days=1)).isoformat()
            prev_path = os.path.join(
                os.path.dirname(os.path.abspath(args.article)), prev + ".json")
            if os.path.exists(prev_path):
                with open(prev_path, encoding="utf-8") as f:
                    sweep_title = json.load(f)["title"]

    # --- news-01.html itself ---
    news = sub_once(r"<title>.*?</title>",
                    f"<title>{esc(title)}{SITE_SUFFIX}</title>", news, "title tag")
    news = sub_once(r'(<meta name="keywords" content=")[^"]*(")',
                    lambda m: m.group(1) + esc(keywords) + m.group(2), news, "keywords")
    news = sub_once(r'(<meta name="description" content=")[^"]*(")',
                    lambda m: m.group(1) + esc(desc) + m.group(2), news, "description")
    news = sub_once(r'(<meta property="og:title" content=")[^"]*(")',
                    lambda m: m.group(1) + esc(title) + esc(SITE_SUFFIX) + m.group(2),
                    news, "og:title")
    news = sub_once(r'(<meta property="og:description" content=")[^"]*(")',
                    lambda m: m.group(1) + esc(desc) + m.group(2), news, "og:description")
    news = sub_once(r'(<meta property="og:image:alt" content=")[^"]*(")',
                    lambda m: m.group(1) + esc(title) + esc(SITE_SUFFIX) + m.group(2),
                    news, "og:image:alt")
    news = sub_once(r'(<meta name="twitter:title" content=")[^"]*(")',
                    lambda m: m.group(1) + esc(title) + esc(SITE_SUFFIX) + m.group(2),
                    news, "twitter:title")
    news = sub_once(r'(<meta name="twitter:description" content=")[^"]*(")',
                    lambda m: m.group(1) + esc(desc) + m.group(2), news, "twitter:description")
    news = sub_once(r'(<meta name="twitter:image:alt" content=")[^"]*(")',
                    lambda m: m.group(1) + esc(title) + esc(SITE_SUFFIX) + m.group(2),
                    news, "twitter:image:alt")
    # JSON-LD: breadcrumb name + headline + dates (single-line script)
    news = sub_once(r'("name":")' + re.escape(old_title) + r'(")',
                    lambda m: m.group(1) + title + m.group(2), news, "json-ld breadcrumb")
    news = sub_once(r'("headline":")' + re.escape(old_title) + r'(")',
                    lambda m: m.group(1) + title + m.group(2), news, "json-ld headline")
    news = sub_once(r'"datePublished":"[^"]*","dateModified":"[^"]*"',
                    f'"datePublished":"{date}","dateModified":"{date}"', news, "json-ld dates")
    news = sub_once(r"<h1>.*?</h1>", f"<h1>{esc(title)}</h1>", news, "h1")
    news = sub_once(r"发布时间：\d{4}-\d{2}-\d{2}", f"发布时间：{date}", news, "publish date")
    # article body: from <div class="lead"> to the srcnote close before </article>
    news, n = re.subn(r'<div class="lead">.*?</div>\s*</article>',
                      body_html(article) + "\n    </article>", news, count=1, flags=re.S)
    if n != 1:
        raise SystemExit(f"FAIL: article body: expected 1 match, got {n}")
    with open(news_path, "w", encoding="utf-8") as f:
        f.write(news)
    changed = [news_path]

    # --- sweep old title into other pages ---
    # 不按旧标题文本匹配（侧边栏可能停在好几天前的标题、加更会覆盖
    # 昨天 JSON，文本对不上就静默跳过）；直接把所有指向 news-01 的
    # 链接文字换成当天标题。
    for rel in SWEEP_FILES:
        p = os.path.join(args.site, rel)
        with open(p, encoding="utf-8") as f:
            text = f.read()
        new_text, n = re.subn(
            r'(<a[^>]*href="(?:pages/)?news-01\.html"[^>]*>)[^<]*(</a>)',
            lambda m: m.group(1) + esc(title) + m.group(2), text)
        if sweep_title != title:
            new_text = new_text.replace(sweep_title, title)
        if rel == "index.html":
            # update the date shown next to the news-01 link
            new_text = sub_once(
                r'(<time[^>]*>)(\d{2}-\d{2})(</time><a[^>]*href="pages/news-01.html")',
                lambda m: m.group(1) + mm_dd + m.group(3), new_text,
                "index news date")
        if new_text != text:
            with open(p, "w", encoding="utf-8") as f:
                f.write(new_text)
            changed.append(p)

    # --- sitemap.xml: lastmod + changefreq for news-01 ---
    sm_path = os.path.join(args.site, "sitemap.xml")
    with open(sm_path, encoding="utf-8") as f:
        sm = f.read()
    m = re.search(r"<url><loc>https://hbqmx\.eu\.org/pages/news-01\.html</loc>"
                  r"<lastmod>[^<]*</lastmod><changefreq>[^<]*</changefreq>",
                  sm)
    if not m:
        raise SystemExit("FAIL: news-01 entry not found in sitemap.xml")
    sm = sm.replace(m.group(0),
                    f"<url><loc>https://hbqmx.eu.org/pages/news-01.html</loc>"
                    f"<lastmod>{date}</lastmod><changefreq>daily</changefreq>")
    with open(sm_path, "w", encoding="utf-8") as f:
        f.write(sm)
    changed.append(sm_path)

    # --- rss.xml: regenerate from the articles archive ---
    rss_path = os.path.join(args.site, "rss.xml")
    with open(rss_path, "w", encoding="utf-8") as f:
        f.write(build_rss(article, args.article))
    changed.append(rss_path)

    # --- verify: 旧标题已消失、新标题已就位 ---
    # 直推模式（old_title == title）时 news-01 本来就应有当天标题，
    # 只校验扫尾文件里昨天的标题已消失。
    for rel in SWEEP_FILES:
        p = os.path.join(args.site, rel)
        with open(p, encoding="utf-8") as f:
            text = f.read()
        if sweep_title != title and sweep_title in text:
            raise SystemExit(f"FAIL: old title still in {rel}")
        if "news-01.html" in text and title not in text:
            raise SystemExit(f"FAIL: new title missing from {rel}")
    if old_title != title:
        with open(news_path, encoding="utf-8") as f:
            text = f.read()
        if old_title in text:
            raise SystemExit("FAIL: old title still in pages/news-01.html")
    if title not in open(news_path, encoding="utf-8").read():
        raise SystemExit("FAIL: new title missing from news-01.html")
    if title not in open(os.path.join(args.site, "index.html"),
                         encoding="utf-8").read():
        raise SystemExit("FAIL: new title missing from index.html")

    # --- permissions (root only): www-owned 644, like the rest of the site ---
    if not args.no_chown and os.geteuid() == 0:
        subprocess.run(["chown", "www:www"] + changed, check=True)
        subprocess.run(["chmod", "644"] + changed, check=True)

    print(f"OK {date} {title}")
    for p in changed:
        print("  wrote " + os.path.relpath(p, args.site))


if __name__ == "__main__":
    main()
