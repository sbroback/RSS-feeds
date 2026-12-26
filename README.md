# RSS-feeds

RSS feeds for sites that don't publish their own, rebuilt every hour by GitHub Actions and hosted on GitHub Pages.

| Site | Feed |
| --- | --- |
| [Artificial Analysis articles](https://artificialanalysis.ai/articles) | https://sbroback.github.io/RSS-feeds/artificial-analysis.xml |

## How it works

`build_feeds.py` finds article links on each site's listing page, then reads the title, summary and date from each new article's metadata tags. Feeds are saved in `public/` and keep the 50 newest articles.

If a check fails, an issue titled "Feed check is failing" is opened and assigned to the owner. It closes itself when a later check succeeds.

## Adding a site

Add an entry to `feeds.json` with the listing page and a pattern that matches its article addresses. The site's articles need `og:title` and `article:published_time` tags. Run `python3 build_feeds.py` to try it; it needs only Python 3.11 or later.
