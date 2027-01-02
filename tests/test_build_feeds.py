import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))
from build_feeds import MAX_LINKS, load_items, parse_date, read_article, update

NOW = datetime(2026, 12, 26, 6, tzinfo=timezone.utc)
FEED = {
    "file": "x.xml",
    "title": "X",
    "description": "X articles",
    "page": "https://x.test/articles",
    "article_pattern": r"https://x\.test/articles/[^/?#]+",
}


def article(title, date):
    return (
        f'<meta property="og:title" content="{title}"/>'
        f'<meta property="og:description" content="About {title}"/>'
        f'<meta property="article:published_time" content="{date}"/>'
    )


class UpdateTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.output = Path(folder.name)
        self.fetched = []
        self.pages = {
            FEED["page"]: '<a href="/articles/a">A</a><a href="/articles/a#top">A</a><a href="/about">About</a>',
            "https://x.test/articles/a": article("A &lt; B", "2026-12-20"),
        }

    def run_update(self):
        def fetch(url):
            self.fetched.append(url)
            return self.pages[url]

        return update(FEED, self.output, NOW, fetch)

    def items(self):
        return load_items(self.output / "x.xml")

    def test_reads_article_metadata(self):
        self.assertEqual(self.run_update(), [])
        [item] = self.items()
        self.assertEqual(item["title"], "A < B")
        self.assertEqual(item["description"], "About A < B")
        self.assertEqual(item["link"], "https://x.test/articles/a")

    def test_keeps_old_articles_and_fetches_only_new_ones(self):
        self.run_update()
        self.pages[FEED["page"]] = '<a href="/articles/b">B</a>'
        self.pages["https://x.test/articles/b"] = article("B", "2026-12-21")
        self.fetched.clear()
        self.run_update()
        self.assertEqual([item["title"] for item in self.items()], ["B", "A < B"])
        self.assertNotIn("https://x.test/articles/a", self.fetched)

    def test_unchanged_page_leaves_file_identical(self):
        self.run_update()
        before = (self.output / "x.xml").read_bytes()
        self.run_update()
        self.assertEqual((self.output / "x.xml").read_bytes(), before)

    def test_one_bad_article_is_reported_without_blocking_others(self):
        self.pages[FEED["page"]] += '<a href="/articles/bad">Bad</a>'
        self.pages["https://x.test/articles/bad"] = "<p>nothing</p>"
        self.assertEqual(len(self.run_update()), 1)
        self.assertEqual(len(self.items()), 1)

    def test_page_without_articles_is_an_error(self):
        self.pages[FEED["page"]] = "<p>redesigned</p>"
        with self.assertRaises(ValueError):
            self.run_update()


    def test_only_the_first_links_are_read(self):
        links = [f"https://x.test/articles/{number}" for number in range(MAX_LINKS + 5)]
        self.pages[FEED["page"]] = "".join(f'<a href="{link}">A</a>' for link in links)
        self.pages.update({link: article("A", "2026-12-20") for link in links})
        self.assertEqual(self.run_update(), [])
        self.assertEqual(self.fetched, [FEED["page"], *links[:MAX_LINKS]])


class FilterTest(unittest.TestCase):
    def test_excluded_author_is_left_out_unless_title_matches(self):
        def page(title, author):
            data = f'"author": {{\n "@type": "Person",\n "name": "{author}"\n}}'
            return article(title, "2026-12-20") + f'<script type="application/ld+json">{{{data}}}</script>'

        base = "https://x.test/articles/"
        pages = {
            FEED["page"]: '<a href="/articles/a"></a><a href="/articles/b"></a><a href="/articles/c"></a>',
            base + "a": page("Auras", "Ann"),
            base + "b": page("AI and minds", "Ann"),
            base + "c": page("Jazz", "Bob"),
        }
        feed = {**FEED, "exclude_authors": ["Ann"], "keep_title_pattern": r"\bAI\b"}
        with tempfile.TemporaryDirectory() as folder:
            self.assertEqual(update(feed, Path(folder), NOW, pages.__getitem__), [])
            items = load_items(Path(folder) / "x.xml")
        self.assertEqual({item["title"]: item["author"] for item in items}, {"AI and minds": "Ann", "Jazz": "Bob"})


class DateTest(unittest.TestCase):
    def test_reads_date_shown_after_a_label(self):
        page = '<meta property="og:title" content="A  | B"/><p>Dec 1, 2026</p><div>Published on</div><div>{}</div>'
        for shown in ("Dec 23, 2026", "December 23, 2026"):
            item = read_article(page.format(shown), "https://x.test/a", NOW, "Published on")
            self.assertEqual(item["date"], datetime(2026, 12, 23, 12, tzinfo=timezone.utc))
            self.assertEqual(item["title"], "A | B")

    def test_title_ending_in_an_empty_author_is_tidied(self):
        page = article("A | ", "2026-12-20")
        self.assertEqual(read_article(page, "https://x.test/a", NOW)["title"], "A")

    def test_reads_date_from_structured_data(self):
        page = (
            '<meta property="og:title" content="A"/>'
            '<script type="application/ld+json">{"@type": "BlogPosting", "datePublished": "2026-12-20"}</script>'
        )
        item = read_article(page, "https://x.test/a", NOW)
        self.assertEqual(item["date"], datetime(2026, 12, 20, 12, tzinfo=timezone.utc))

    def test_site_name_is_removed_from_title(self):
        item = read_article(article("A | X", "2026-12-20"), "https://x.test/a", NOW, title_suffix=" | X")
        self.assertEqual(item["title"], "A")

    def test_missing_labelled_date_is_an_error(self):
        with self.assertRaises(ValueError):
            read_article('<meta property="og:title" content="A"/>', "https://x.test/a", NOW, "Published on")

    def test_date_only_is_noon_utc_but_never_in_the_future(self):
        self.assertEqual(parse_date("2026-12-20", NOW).hour, 12)
        self.assertEqual(parse_date("2026-12-26", NOW), NOW)


if __name__ == "__main__":
    unittest.main()
