import unittest
from backend.nutrition.rules import parse
HEADER='整合編號,樣品名稱,分析項,含量單位,每100克含量\n'
class NutritionSourceReport(unittest.TestCase):
    def test_report(self):
        report={}
        a=parse(HEADER+'TEST,測試樣品,熱量,kcal,1\nTEST,測試樣品,粗蛋白,mg,2\nTEST,測試樣品,鈉,mg,NaN\nTEST,測試樣品,其他,g,3\n',report)
        self.assertEqual(len(a),1)
        self.assertEqual(report['rows'],4)
        self.assertEqual(report['unit_mismatch'],1)
        self.assertEqual(report['missing_or_invalid'],1)
        self.assertEqual(report['other_analysis'],1)
        self.assertEqual(report['coverage']['energy'],1)
        self.assertEqual(report['coverage']['protein'],0)
    def test_duplicate_header(self):
        with self.assertRaises(ValueError):parse(HEADER.rstrip()+',分析項\nTEST,測試樣品,熱量,kcal,1,粗脂肪\n')
