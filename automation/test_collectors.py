from contextlib import redirect_stderr
from io import StringIO
from unittest.mock import patch
from datetime import date
import unittest
from collectors import fetch_news


class AtomTests(unittest.TestCase):
    def test_atom_keeps_primary_publication_date_and_summary(self):
        feed=b'''<feed xmlns="http://www.w3.org/2005/Atom"><entry>
        <title>Research update</title><link href="https://example.com/update"/>
        <published>2026-12-21T01:00:00Z</published><updated>2026-12-23T01:00:00Z</updated>
        <summary>The source's actual summary.</summary><content>Other content.</content>
        </entry></feed>'''
        rows=fetch_news.parse_rss_or_atom(feed,'Example','Official Update',date(2026,12,22),date(2026,12,21))
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]['summary'],"The source's actual summary.")
        self.assertEqual(rows[0]['date'],'Dec 21, 2026')

class RecoveryTests(unittest.TestCase):
    today = date(2026,12,31)
    yesterday = date(2026,12,30)
    sitemap = b'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"/>'

    def anthropic(self, listing, pages=None, sitemap=None):
        responses = {'https://www.anthropic.com/news':listing.encode(),
                     'https://www.anthropic.com/sitemap.xml':sitemap or self.sitemap}
        responses.update(pages or {})
        with patch.object(fetch_news,'fetch',side_effect=responses.__getitem__) as get, redirect_stderr(StringIO()) as log:
            rows=fetch_news.fetch_anthropic(self.today,self.yesterday)
        return rows, log.getvalue(), get.call_count

    def test_newsroom_clock_and_script_dates_are_not_article_dates(self):
        listing = ('<span>December 31, 2026</span><script>"December 30, 2026"</script>'
                   '<article><time>Dec 21, 2026</time><a href="/old"><h2>Release</h2></a></article>')
        rows, log, calls=self.anthropic(listing)
        self.assertEqual(rows,[])
        self.assertIn('[OK] Anthropic',log)
        self.assertEqual(calls,2)

    def test_matching_news_card_requires_verified_publication_date(self):
        listing = ('<li><a href="/research/new"><h3>New</h3></a>'
                   '<time datetime="2026-12-30">Yesterday</time></li>')
        url='https://www.anthropic.com/research/new'
        rows, log, _=self.anthropic(listing,{url:b'<title>New</title><dt>Published</dt><dd><time datetime="2026-12-30"></time></dd>'})
        self.assertEqual([r['url'] for r in rows],[url])
        self.assertIn('[OK] Anthropic',log)
        rows, log, _=self.anthropic(listing,{url:b'<title>New</title><time>December 30, 2026</time>'})
        self.assertEqual(rows,[])
        self.assertIn('[FAIL] Anthropic',log)

    def test_unreadable_listing_is_not_a_quiet_day(self):
        rows, log, _=self.anthropic('<html>Unavailable</html>')
        self.assertEqual(rows,[])
        self.assertIn('[FAIL] Anthropic',log)

    def test_sitemap_lastmod_does_not_republish_old_news(self):
        url='https://www.anthropic.com/news/old'
        sitemap=self.sitemap.replace(b'/>',b'><url><loc>'+url.encode()+b'</loc><lastmod>2026-12-30</lastmod></url></urlset>')
        rows, _, _=self.anthropic('',{url:b'<title>Old</title><script>{"datePublished":"2020-10-10"}</script>'},sitemap)
        self.assertEqual(rows,[])

    def test_valley_matches_date_and_title_inside_one_issue(self):
        card=('<a href="/p/example"><time dateTime="2026-12-30T12:00:00Z">Dec 30</time>'
              '<h2>One &amp; two</h2><p>Details</p></a>')
        extra=('<a href="/p/other"><time>Dec 30, 2026</time></a><a href="/p/wrong"><h2>Wrong</h2></a>'
               '<a href="/p/stale"><h2>Old</h2><time>Jan 1, 2025</time></a>')
        rows=fetch_news.parse_valley_archive(extra+card+card,self.today,self.yesterday)
        self.assertEqual([r['title'] for r in rows],['One & two'])
        self.assertEqual(rows[0]['url'],'https://www.theaivalley.com/p/example')
        self.assertEqual(rows[0]['published_at'],'2026-12-30T12:00:00+00:00')
        with self.assertRaises(ValueError):
            fetch_news.parse_valley_archive('<html>Unavailable</html>',self.today,self.yesterday)

    def test_scsp_official_fallback_when_newsletter_unavailable(self):
        src=next(row for row in fetch_news.RSS_SOURCES if row['name']=='SCSP')
        xml=b'<rss><channel><item><title>Report</title><link>https://www.scsp.ai/report</link><pubDate>Wed, 30 Dec 2026 13:30:00 GMT</pubDate></item></channel></rss>'
        with patch.object(fetch_news,'fetch',side_effect=[PermissionError(),xml]) as get,redirect_stderr(StringIO()) as log:
            rows=fetch_news.fetch_rss_source('SCSP',src['category'],src['rss_urls'],self.today,self.yesterday)
        self.assertEqual(get.call_args.args[0],'https://www.scsp.ai/feed/')
        self.assertEqual(rows[0]['title'],'Report')
        self.assertIn('[OK] SCSP',log.getvalue())
        self.assertNotIn('[FAIL]',log.getvalue())


if __name__=='__main__':unittest.main()
