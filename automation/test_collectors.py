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

if __name__=='__main__':unittest.main()
