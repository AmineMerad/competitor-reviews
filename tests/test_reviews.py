import os, sys, unittest
from datetime import datetime
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import reviews as R

APP_META = {"im:name": {"label": "Wahed"}, "id": {"label": "https://apps.apple.com/..."}}
def ios_entry(i, rating="4", text="good"):
    return {"id": {"label": str(i)}, "author": {"name": {"label": "u"}},
            "im:rating": {"label": rating}, "im:version": {"label": "3.66.0"},
            "title": {"label": "t"}, "content": {"label": text},
            "updated": {"label": "2026-12-01T10:00:00-07:00"}, "im:voteSum": {"label": "2"}}

class T(unittest.TestCase):
    def test_ios_skips_metadata_and_handles_single_dict(self):
        rows = R.parse_ios_entries([APP_META, ios_entry(1), ios_entry(2, "1")], "Wahed", "1", "us")
        self.assertEqual([r["rating"] for r in rows], [4, 1])
        one = R.parse_ios_entries(ios_entry(9), "Wahed", "1", "us")
        self.assertEqual(len(one), 1)
        self.assertEqual(R.parse_ios_entries(None, "Wahed", "1", "us"), [])

    def test_play_normalize(self):
        items = [{"reviewId": "a", "userName": "x", "content": "bad", "score": 1, "thumbsUpCount": 3,
                  "reviewCreatedVersion": "1.2", "at": datetime(2026, 12, 1, 8, 0), "replyContent": "sorry"}]
        r = R.normalize_play(items, "Sarwa", "co.sarwa", "ae")[0]
        self.assertEqual((r["store"], r["rating"], r["developer_reply"]), ("android", 1, "sorry"))
        self.assertTrue(r["review_date"].startswith("2026-12-01T08:00"))

    def test_upsert_dedupes_and_updates_edits(self):
        db = R.connect(":memory:")
        rows = R.parse_ios_entries([ios_entry(1), ios_entry(2)], "Wahed", "1", "us")
        self.assertEqual(R.upsert(db, rows), 2)
        self.assertEqual(R.upsert(db, rows), 0)  # re-run: nothing new
        edited = R.parse_ios_entries([ios_entry(1, "5", "edited")], "Wahed", "1", "us")
        self.assertEqual(R.upsert(db, edited), 0)
        self.assertEqual(db.execute("SELECT rating,text FROM reviews WHERE review_id='1'").fetchone(), (5, "edited"))
        self.assertEqual(db.execute("SELECT COUNT(*) FROM reviews").fetchone()[0], 2)

if __name__ == "__main__":
    unittest.main()
