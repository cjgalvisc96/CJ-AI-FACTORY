import json
import unittest

from app import server


class ServerTest(unittest.TestCase):
    def test_health(self):
        status, _, body = server.respond("/healthz")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["status"], "ok")

    def test_features_are_well_formed_and_unique(self):
        status, _, body = server.respond("/features")
        features = json.loads(body)
        self.assertEqual(status, 200)
        self.assertTrue(all(f.get("id") and f.get("title") for f in features))
        self.assertEqual(len({f["id"] for f in features}), len(features))

    def test_home_lists_features(self):
        status, content_type, body = server.respond("/")
        self.assertEqual(status, 200)
        self.assertIn("text/html", content_type)
        for feature in server.features():
            self.assertIn(feature["title"], body)

    def test_unknown_path(self):
        self.assertEqual(server.respond("/nope")[0], 404)


if __name__ == "__main__":
    unittest.main()
