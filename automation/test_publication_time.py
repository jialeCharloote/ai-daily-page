from datetime import datetime
import json
from pathlib import Path
import tempfile
import unittest

from publication_time import convert_page, local_time, masthead, refresh_display, source_date


class PacificDisplayTests(unittest.TestCase):
    def page(self, key='2026-12-23', issued='Dec 22, 13:36 PST'):
        date=datetime.strptime(key,'%Y-%m-%d').strftime('%B %d, %Y').replace(' 0',' ')
        return (f'<html><title>AI Daily — {date}</title><body><div class="mh-date">'
                f'{date} · Beijing UTC+8<br>issued {issued}</div>'
                '<span class="hero-tag-cell">2026-12-23 05:00</span>'
                '<span class="si-tag">Dec 23, 2026</span>'
                '<img src="covers/original.jpg"><a href="https://example.com/story">Story</a>'
                f'<footer>{date}</footer></body></html>')

    def test_winter_day_rollover_and_original_issue_time(self):
        result,day=convert_page(self.page(),'2026-12-23')
        self.assertEqual(day,'2026-12-22')
        self.assertIn('December 22, 2026 · PST',result)
        self.assertIn('issued 13:36 PST',result)
        self.assertIn('Dec 22, 13:00 PST',result)
        self.assertIn('Dec 23, 2026</span>',result)  # Date-only news not guessed.
        self.assertIn('covers/original.jpg',result)
        self.assertIn('https://example.com/story',result)
        self.assertEqual(convert_page(result,'2026-12-23'),(result,day))

    def test_summer_uses_pdt(self):
        result,day=convert_page(self.page('2026-08-12','Aug 12, 06:23 PT'),'2026-08-12')
        self.assertIn('August 12, 2026 · PDT',result)
        self.assertEqual(day,'2026-08-12')

    def test_new_year_keeps_previous_year_when_pacific_date_rolls_back(self):
        result,day=convert_page(self.page('2027-01-01','Dec 31, 13:00 PST'),'2027-01-01')
        self.assertEqual(day,'2026-12-31')
        self.assertIn('December 31, 2026',result)

    def test_daylight_saving_boundary_and_aware_time_required(self):
        before=datetime.fromisoformat('2026-03-08T09:59:00+00:00')
        after=datetime.fromisoformat('2026-03-08T10:00:00+00:00')
        self.assertIn('01:59 PST',masthead(before))
        self.assertIn('03:00 PDT',masthead(after))
        with self.assertRaises(ValueError): local_time(datetime(2026,12,22))

    def test_video_and_date_only_news(self):
        self.assertEqual(source_date({'kind':'youtube','date':'2026-07-01 09:00'}),'Jun 30, 18:00 PDT')
        self.assertEqual(source_date({'kind':'news','date':'Jul 01, 2026'}),'Jul 01, 2026')

    def test_migration_preserves_archive_urls_images_and_timestamp_instant(self):
        with tempfile.TemporaryDirectory() as temp:
            repo=Path(temp);(repo/'archive').mkdir();(repo/'covers').mkdir()
            (repo/'index.html').write_text(self.page())
            (repo/'archive/2026-12-23.html').write_text(self.page())
            (repo/'archive/index.html').write_text('<div>Beijing Time · UTC+8</div><a href="2026-12-23.html"><span class="issue-date">2026-12-23</span></a>')
            cover=repo/'covers/original.jpg';cover.write_bytes(b'untouched image')
            original=datetime.fromisoformat('2026-12-23T05:36:18+08:00')
            (repo/'publication-status.json').write_text(json.dumps({'day':'2026-12-23','compiled_at':original.isoformat()}))
            self.assertTrue(refresh_display(repo))
            state=json.loads((repo/'publication-status.json').read_text())
            self.assertEqual(state['day'],'2026-12-23')
            self.assertEqual(state['display_day'],'2026-12-22')
            self.assertEqual(datetime.fromisoformat(state['compiled_at']).timestamp(),original.timestamp())
            self.assertIn('href="2026-12-23.html"><span class="issue-date">2026-12-22</span>',(repo/'archive/index.html').read_text())
            self.assertEqual(cover.read_bytes(),b'untouched image')
            self.assertEqual(refresh_display(repo),[])


if __name__=='__main__': unittest.main()
