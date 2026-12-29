"""僅人工測試資料，不代表真實價格；不連線 DB。"""
import csv,io,unittest
from datetime import datetime,timezone,timedelta
from decimal import Decimal
from backend.pricing.domain.verified_import import COLUMNS, parse_verified_csv, decision, source_url
NOW=datetime(2026,12,12,tzinfo=timezone.utc)
BASE=['全聯','測試用品（非真實資料）','1.23','TWD','2.125','包','https://example.com/synthetic-test','2026-12-11T12:00:00+08:00','unknown']
def fixture(rows,columns=COLUMNS):
    out=io.StringIO();w=csv.writer(out);w.writerow(columns);w.writerows(rows);return out.getvalue()
def rows(data=BASE):
    return parse_verified_csv(fixture([data]),NOW)
class VerifiedPriceRules(unittest.TestCase):
    def test_numeric_and_source(self):
        a=rows()[0]
        self.assertEqual(a['price'],Decimal('1.23'));self.assertEqual(a['package_quantity'],Decimal('2.125'))
        self.assertEqual(a['observed_at'].isoformat(),'2026-12-11T04:00:00+00:00')
        self.assertEqual(a['source_type'],'verified')
    def test_reject_untrusted_source_format(self):
        for url in ['http://example.com','https://127.0.0.1/q','https://localhost','https://x.local','https://x.invalid','https://x:secret@example.com','https://example.com:0','https://example.com/\nabc']:
            with self.subTest(url=url),self.assertRaises(ValueError):source_url(url)
    def test_invalid_fields(self):
        for i,v in [(0,'無此店'),(1,''),(2,'1.234'),(2,'NaN'),(2,'0'),(3,'USD'),(4,'0.0001'),(4,'1000000'),(7,'2026-12-11'),(7,'2026-12-13T00:00:00Z'),(8,'invalid')]:
            with self.subTest(i=i,v=v),self.assertRaises(ValueError):
                a=BASE.copy();a[i]=v;rows(a)
    def test_no_empty_duplicate_or_extra_headers(self):
        for content in [fixture([]),fixture([BASE,BASE]),fixture([BASE],COLUMNS+('extra',))]:
            with self.assertRaises(ValueError):parse_verified_csv(content,NOW)
    def test_observation_order(self):
        row=rows()[0]
        self.assertEqual(decision(None,row),'insert');self.assertEqual(decision(row,row),'unchanged')
        self.assertEqual(decision(row,{**row,'observed_at':row['observed_at']+timedelta(seconds=1)}),'update')
        with self.assertRaises(ValueError):decision(row,{**row,'observed_at':row['observed_at']-timedelta(seconds=1)})
        with self.assertRaises(ValueError):decision(row,{**row,'price':Decimal('2')})
