# RSS-feeds

RSS feeds for sites that don't publish their own, rebuilt every hour by GitHub Actions and hosted on GitHub Pages.

| Site | Feed |
| --- | --- |
| [Artificial Analysis articles](https://artificialanalysis.ai/articles) | https://sbroback.github.io/RSS-feeds/artificial-analysis.xml |
| [Civitas Outlook](https://www.civitasoutlook.com/) | https://sbroback.github.io/RSS-feeds/civitas-outlook.xml |
| [Surge AI blog](https://surgehq.ai/blog) | https://sbroback.github.io/RSS-feeds/surge-ai.xml |
| [Tetragrammaton essays](https://www.tetragrammaton.com/articles) (filtered) | https://sbroback.github.io/RSS-feeds/tetragrammaton.xml |

## How it works

`build_feeds.py` finds article links on each site's listing page, then reads the title, summary and date from each new article's metadata tags. Feeds are saved in `public/` and keep the 50 newest articles. Each check looks at the first 30 article links on the page.

If a check fails, an issue titled "Feed check is failing" is opened and assigned to the owner. It closes itself when a later check succeeds.

## Adding a site

Add an entry to `feeds.json` with the listing page and a pattern that matches its article addresses. The site's articles need an `og:title` tag, and either an `article:published_time` tag or a `datePublished` value in their JSON-LD data. If a site only shows the date as text, such as "Published on Dec 23, 2026", set `date_label` to the words before the date. If its titles end with the site's name, set `title_suffix` to that ending to remove it. To leave out some writers, list them in `exclude_authors`; `keep_title_pattern` lets their articles through when the title matches. To leave out a series by its address, exclude it in the article pattern. Run `python3 build_feeds.py` to try it; it needs only Python 3.11 or later.
