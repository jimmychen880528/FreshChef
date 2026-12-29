"""只使用人工測試 CSV 字串；這些數值不是官方資料且不匯入開發 DB。"""
import csv,io,tempfile,unittest,zipfile,hashlib
from pathlib import Path
from backend.nutrition.rules import parse, read_data, query_text, result_rows, NUTRIENTS

COLS=["整合編號","樣品名稱","俗名","內容物描述","分析項","含量單位","每100克含量"]
def fixture(rows):
    buf=io.StringIO();w=csv.writer(buf);w.writerow(COLS);w.writerows(rows);return buf.getvalue()
ROW=["TEST-ONLY","測試樣品","測試別名","人工測試資料","熱量","kcal","1.234567"]

class NutritionRules(unittest.TestCase):
    def test_parse_null_and_units(self):
        rows=parse(fixture([ROW,[*ROW[:4],"鈉","mg","0"],[*ROW[:4],"糖質總量","mg","12"],[*ROW[:4],"粗蛋白","g","Tr"]]))
        x=rows[0]
        self.assertEqual(str(x["energy"]),"1.234567")
        self.assertEqual(x["sodium"],0)
        self.assertIsNone(x["sugar"]);self.assertIsNone(x["protein"])
        r=result_rows(rows,"測試樣品")[0]
        self.assertIsNone(r["nutrients"]["fiber"]);self.assertEqual(r["nutrients"]["sodium"],0)
    def test_conflict_and_missing_fields(self):
        with self.assertRaises(ValueError):parse(fixture([ROW,[*ROW[:-1],"2"]]))
        with self.assertRaises(ValueError):parse("name,energy\na,1")
        with self.assertRaises(ValueError):parse(fixture([[*ROW[:-1],"NaN"]]))
    def test_query(self):
        self.assertEqual(query_text("  雞蛋 "),"雞蛋")
        for q in (""," ","x"*81,"bad\x00input"):
            with self.assertRaises(ValueError):query_text(q)
    def test_exact_alias_first_and_cap(self):
        def row(i,name,alias=""):return dict(id=str(i),name=name,aliases=alias,description="",**dict.fromkeys(NUTRIENTS))
        rows=[row(i,f"測試番茄{i}") for i in range(55)]+[row("alias","Z","其他、番茄")]
        r=result_rows(rows,"番茄")
        self.assertEqual(len(r),50);self.assertEqual(r[0]["id"],"alias")
    def test_zip_and_cp950(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"test.csv";raw=fixture([ROW]).encode("cp950");p.write_bytes(raw)
            content,digest=read_data(p);self.assertEqual(digest,hashlib.sha256(raw).hexdigest());self.assertEqual(parse(content)[0]["id"],"TEST-ONLY")
            z=Path(d)/"test.zip"
            with zipfile.ZipFile(z,'w') as f:f.writestr("data.csv",fixture([ROW]).encode("utf-8-sig"))
            self.assertEqual(parse(read_data(z)[0])[0]["id"],"TEST-ONLY")
            with zipfile.ZipFile(z,'a') as f:f.writestr("another.csv",b"x")
            with self.assertRaises(ValueError):read_data(z)
