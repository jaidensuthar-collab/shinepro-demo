"""Tests for the K2 relevance filter, using real titles the monitor has seen.
Run: python3 -m unittest test_k2filter.py"""

import unittest

from k2filter import explain


def sig(step, title, utility="", kv="", priority="", source=""):
    return {"step": step, "title": title, "utility": utility, "voltage_kv": kv,
            "priority": priority, "source": source}


class K2FilterTests(unittest.TestCase):
    def test_new_route_case_is_kept_and_explained(self):
        out = explain(sig("4-5 PUCT route case opened",
                          "Application Of Texas-New Mexico Power Company To Amend Its Certificate Of Convenience "
                          "And Necessity For The White Baker To Bottlebrush 345-Kv Transmission Line Project In "
                          "Pecos County", "TNMP", "345"))
        self.assertEqual(out["importance"], "High")
        self.assertEqual(out["project"], "White Baker To Bottlebrush 345-kV")
        self.assertEqual(out["where"], "Pecos County")
        self.assertIn("TNMP asked the Texas PUC", out["what_happened"])

    def test_multi_county_case(self):
        out = explain(sig("4-5", "Application Of Oncor To Amend Its Certificate Of Convenience And Necessity For "
                                 "The Consavvy Switch To Long Creek Switch 345 Kv Transmission Line Project In "
                                 "Glasscock, Howard, And Taylor Counties", "Oncor", "345"))
        self.assertEqual(out["where"], "Glasscock, Howard, Taylor counties")

    def test_rebuilds_small_lines_and_gen_ties_are_dropped(self):
        self.assertIsNone(explain(sig("4-5", "For The Mt Pleasant-Petty 69-Kv Rebuild And Upgrade Transmission "
                                             "Line In Titus County", "SWEPCO", "69")))
        self.assertIsNone(explain(sig("4-5", "For The Proposed Egan To Highpoint 138-Kv Transmission Line "
                                             "Rebuild Project In Johnson County", "Brazos Electric", "138")))
        self.assertIsNone(explain(sig("4-5", "For The Sand Bluff To Bob Creek Wind 345-Kv Transmission Line In "
                                             "Glasscock And Sterling Counties", "WETT", "345")))
        self.assertIsNone(explain(sig("3 utility", "McGee Switch - Sisters Solar POI 345kV Transmission Line "
                                                   "Project", "Oncor", "345")))
        self.assertIsNone(explain(sig("3 utility", "Fair Oaks Ranch Communities Reliability Project", "CPS Energy")))

    def test_10_kv_and_up_kept(self):
        # Dec 8: the monitor matches the lines list (10 kV and up); 115 kV was the floor before.
        self.assertIsNotNone(explain(sig("4p", "Construct New 115 kV Transmission Line, Hale County", "Xcel Energy", "115")))
        out = explain(sig("4p", "Construct New 69 kV Transmission Line, Hale County", "Xcel Energy", "69"))
        self.assertIsNotNone(out)
        self.assertEqual(out["importance"], "Medium")
        # Work on an existing small line is still not new capacity.
        self.assertIsNone(explain(sig("4p", "Rebuild 69 kV Transmission Line, Hale County", "Xcel Energy", "69")))

    def test_ercot_status_updates_dropped_scopes_kept(self):
        self.assertIsNone(explain(sig("2", "EIR Status Update TNMP Climax to Bells Area Project", "TNMP")))
        out = explain(sig("2", "Oncor Rockhound to Longshore 345 kV Double Circuit Line Project", "Oncor", "345"))
        self.assertEqual(out["importance"], "High")
        self.assertIsNone(explain(sig("2", "EIR Scope Oncor Rockhound to Longshore 345 kV Line", "Oncor", "345")))
        self.assertIsNone(explain(sig("2", "26RPG022 AEN Dunlap to Decker 138-kV Line Project Overview", "", "138")))
        self.assertIsNotNone(explain(sig("2", "ERCOT RPG CTT PH Reliability Transmission Plan Presentation")))

    def test_project_pages_need_big_unbuilt_lines(self):
        self.assertIsNone(explain(sig("3 utility", "Laredo - University Transmission Improvements Project", "AEP Texas")))
        self.assertIsNone(explain({"step": "3 utility", "title": "North McCamey to Sand Lake", "utility": "LCRA TSC",
                                   "voltage_kv": "345", "note": "completed"}))
        self.assertIsNotNone(explain(sig("3 utility", "Hillje-Blu Lacy Transmission Improvement Project",
                                         "AEP Texas", "765")))

    def test_route_case_paperwork_dropped_decisions_kept(self):
        self.assertIsNone(explain(sig("5-6", "EPE'S RESPONSE TO SOAH ORDER NO. 2 REGARDING INTERVENORS WHO DID "
                                             "NOT FILE TESTIMONY", "El Paso Electric", priority="Medium")))
        out = explain(sig("5-6", "NOTICE OF APPROVAL", "PUC", priority="High", source="PUCT Docket 59475 item 7000"))
        self.assertEqual(out["importance"], "High")
        self.assertIn("Decision news", out["what_happened"])

    def test_news_needs_a_specific_line(self):
        self.assertIsNone(explain(sig("3+", "Competitive transmission in Texas could save ratepayers billions")))
        out = explain(sig("3+", "Open house set for 765-kV line near Victoria - Victoria Advocate"))
        self.assertEqual(out["importance"], "High")

    def test_india_cea_plan_news_dropped(self):
        # Dec 9: India's Central Electricity Authority (CEA) news is not a U.S. plan.
        self.assertIsNone(explain(sig("2+", "CEA Raises 765 kV Switchgear Capacity Requirement - Urban Acres", kv="765")))

    def test_canada_open_house_news_dropped(self):
        # Dec 10: Barrie-to-Sudbury is a Hydro One line in Ontario, Canada.
        self.assertIsNone(explain(sig("3+ news (open houses, routes)",
                                      "Open house hears concerns about Barrie-to-Sudbury transmission line - CTV News")))
        self.assertIsNotNone(explain(sig("3+ news (open houses, routes)",
                                         "Mount Calm residents weigh in on proposed Hill, Limestone County power line")))

    def test_product_demo_news_dropped(self):
        # Dec 10: an Enphase product demo names 34.5 kV but no line or site.
        self.assertIsNone(explain(sig("3+ news (open houses, routes)",
                                      "Enphase Energy Demonstrates IQ Solid-State Transformer Technology "
                                      "Converting 34.5 kV AC to 800 VDC for AI Data Centers - The Manila Times")))
        self.assertIsNotNone(explain(sig("3+ news (open houses, routes)",
                                         "Another proposed transmission line raises concerns among Mount Calm landowners")))


if __name__ == "__main__":
    unittest.main()
