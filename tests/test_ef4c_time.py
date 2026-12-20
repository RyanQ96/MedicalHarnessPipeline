from unittest import TestCase
from scripts.ef4c_time import probe, times


class TimeTest(TestCase):
    def test_same_unit_conflict_only(self):
        g = [dict(requirement="Efficacy at week 8", ids=["V1", "V2"])]
        for line, expected in [("Month 8", "no comparable value"), ("week 8", "time mentioned"),
                               ("6 weeks", "different time printed"), ("No time", "no comparable value")]:
            with self.subTest(line=line):
                r = probe(g, {"V1": line, "V2": "The week 12 response rate was 34%."})
                self.assertEqual(r[0]["status"], expected)

    def test_multiple_requests_and_publication_dates(self):
        self.assertEqual(times("A report in 2024 on adults aged 65"), set())
        self.assertEqual(probe([dict(requirement="day 2 vs day 4", ids=["V1"])], {}), [])
        self.assertEqual(probe([dict(requirement="day 3", ids=[])], {}), [])
