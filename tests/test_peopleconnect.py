"""Checks for the PeopleConnect rule in tools/build_catalog.py. Run: python3 -m unittest discover -s tests"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))
import build_catalog as bc  # noqa: E402


def src(**kw):
    s = {"id": "x", "name": "X", "website": "https://x.com", "category": "people_search", "channel": "web_form",
         "requiredFields": ["full_name"], "verification": "unknown", "confidence": "listed"}
    s.update(kw)
    return s


class PeopleConnectTest(unittest.TestCase):
    def test_hosts(self):
        self.assertTrue(bc.peopleconnect_host("support@mailer.intelius.com"))
        self.assertTrue(bc.peopleconnect_host("privacy@InstantCheckmate.com"))
        self.assertTrue(bc.peopleconnect_host("https://suppression.peopleconnect.us/login"))
        self.assertTrue(bc.peopleconnect_host("https://www.truthfinder.com/opt-out/v2/submit/"))
        self.assertFalse(bc.peopleconnect_host("https://notintelius.com/"))
        self.assertFalse(bc.peopleconnect_host("help@truthfinder.com.evil.example"))
        self.assertFalse(bc.peopleconnect_host(None))
        self.assertFalse(bc.peopleconnect_host(""))

    def test_peopleconnect_email_is_dropped(self):
        s = src(email="rivacy@truthfinder.com", optOutUrl="https://www.truthfinder.com/opt-out/v2/submit/")
        self.assertTrue(bc.apply_peopleconnect(s))
        self.assertNotIn("email", s)
        self.assertEqual(s["channel"], "guided")
        self.assertEqual(s["optOutUrl"], bc.PEOPLECONNECT_PORTAL)
        self.assertEqual(s["owner"], "PeopleConnect")
        self.assertIn("removal_via_parent", s["flags"])
        self.assertIn("asks_birth_date", s["flags"])
        bc.check_source(s)

    def test_own_email_is_kept(self):
        s = src(email="feedback@criminal.com", optOutUrl="https://www.truthfinder.com/opt-out/v2/submit/")
        self.assertTrue(bc.apply_peopleconnect(s))
        self.assertEqual(s["email"], "feedback@criminal.com")
        self.assertEqual(s["channel"], "email")
        bc.check_source(s)

    def test_parent_site_has_no_via_parent_flag(self):
        s = src(id="intelius", website="https://www.intelius.com", channel="email", email="support@mailer.intelius.com")
        self.assertTrue(bc.apply_peopleconnect(s))
        self.assertNotIn("removal_via_parent", s["flags"])
        self.assertEqual(s["channel"], "guided")

    def test_other_sites_untouched(self):
        s = src(email="privacy@spokeo.com", optOutUrl="https://www.spokeo.com/optout", website="https://www.spokeo.com")
        before = dict(s)
        self.assertFalse(bc.apply_peopleconnect(s))
        self.assertEqual(s, before)

    def test_idempotent(self):
        s = src(email="support@mailer.intelius.com", optOutUrl="https://www.intelius.com/privacy-center")
        bc.apply_peopleconnect(s)
        once = dict(s, flags=list(s["flags"]))
        bc.apply_peopleconnect(s)
        self.assertEqual(s, once)

    def test_new_flag_is_known(self):
        self.assertIn("one_optout_per_listing", bc.FLAGS)


if __name__ == "__main__":
    unittest.main()
