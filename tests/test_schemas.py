import unittest
from pydantic import ValidationError
from backend.identity.schemas import Register, UserUpdate, Login, AdminLogin

class Schemas(unittest.TestCase):
    def test_normalization(self):
        data=Register(email=" DEMO@EXAMPLE.COM ",password="secret123",display_name=" 測試 ")
        self.assertEqual(data.email,"demo@example.com")
        self.assertEqual(data.display_name,"測試")
    def test_short_password(self):
        with self.assertRaises(ValidationError): Login(email="x@example.com",password="1234")
    def test_bad_email(self):
        with self.assertRaises(ValidationError): Login(email="bad",password="secret123")
    def test_patch_missing(self):
        self.assertEqual(UserUpdate().model_fields_set,set())
    def test_patch_null(self):
        with self.assertRaises(ValidationError): UserUpdate(display_name=None)
    def test_patch_number(self):
        with self.assertRaises(ValidationError): UserUpdate(display_name=123)
    def test_admin_trim(self):
        self.assertEqual(AdminLogin(username=" admin ",password="any").username,"admin")
if __name__=="__main__":
    unittest.main()
