"""離線 Pydantic 與到期通知規則；不依賴 PostgreSQL。"""
import unittest
from datetime import date,timedelta
from pydantic import ValidationError
from backend.household.schemas import FamilySettingsInput, MemberCreate, MemberPatch
from backend.notifications.schemas import NotificationUpdate
from backend.notifications.rules import notification_type, notification_message

class HouseholdSchemas(unittest.TestCase):
    def test_servings_limits(self):
        for value in (1,12):
            self.assertEqual(FamilySettingsInput(servings=value).servings,value)
        for value in (0,13,1.5,"2",True,None):
            with self.subTest(value=value),self.assertRaises(ValidationError):
                FamilySettingsInput(servings=value)

    def test_create_requires_name(self):
        for data in ({},{"name":""},{"name":"  "},{"name":"x"*101},{"name":1},{"name":None}):
            with self.subTest(data=data),self.assertRaises(ValidationError): MemberCreate(**data)

    def test_create_normalizes(self):
        data=MemberCreate(name=" 家人 ",allergens=[" 牛奶 ","牛奶","花生"],notes="備註")
        self.assertEqual(data.model_dump(exclude_unset=True),
                         {"name":"家人","allergens":["牛奶","花生"],"notes":"備註"})

    def test_patch_only_supplied(self):
        self.assertEqual(MemberPatch(allergens=[]).model_dump(exclude_unset=True),{"allergens":[]})
        self.assertEqual(MemberPatch(notes="").model_dump(exclude_unset=True),{"notes":""})
        self.assertEqual(MemberPatch(name="家人").model_dump(exclude_unset=True),{"name":"家人"})

    def test_patch_reject_bad_input(self):
        for data in ({},{"allergens":None},{"allergens":"牛奶"},{"allergens":[1]},{"allergens":[" "]},
                     {"allergens":["x"*101]},{"allergens":["a\x00b"]},{"notes":None},{"notes":"牛"*30000},
                     {"user_id":1},{"name":"a\x00b"}):
            with self.subTest(data={k:type(v).__name__ for k,v in data.items()}),self.assertRaises(ValidationError):
                MemberPatch(**data)

    def test_read_boolean(self):
        for v in (True,False): self.assertIs(NotificationUpdate(read=v).read,v)
        for v in (1,"true",None):
            with self.subTest(value=v),self.assertRaises(ValidationError): NotificationUpdate(read=v)

    def test_date_boundary(self):
        today=date(2026,12,12)
        for days in (1,3,5):
            for delta,expected in ((-1,"expired"),(0,"expiring"),(days,"expiring"),(days+1,None)):
                self.assertEqual(notification_type("remaining",None,today+timedelta(days=delta),today,days),expected)

    def test_ineligible(self):
        today=date(2026,12,12)
        self.assertIsNone(notification_type("depleted",None,today,today,3))
        self.assertIsNone(notification_type("remaining",today,today,today,3))
        self.assertIsNone(notification_type("remaining",None,None,today,3))

    def test_message(self):
        self.assertEqual(notification_message("牛奶","expired",date(2026,12,12)),"牛奶 已過期（效期 2026-12-12）")

if __name__=="__main__": unittest.main()
