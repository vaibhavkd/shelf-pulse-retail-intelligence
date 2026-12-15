import base64
import os
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from fastapi.testclient import TestClient

temporary = tempfile.TemporaryDirectory()
os.environ["SHELF_PULSE_DB"] = os.path.join(temporary.name, "test.db")

import main


class ShelfPulseTests(unittest.TestCase):
    def setUp(self):
        main.init_db()
        with main.db() as connection:
            connection.execute("DELETE FROM stores")
        self.client = TestClient(main.app)

    def test_catalog_and_cascading_delete(self):
        store = self.client.post("/stores", json={"name": "  Main  ", "location": "Town"}).json()
        self.assertEqual(store["name"], "Main")
        shelf = self.client.post("/shelves", json={"store_id": store["id"], "name": "Drinks"}).json()
        self.assertEqual(self.client.get("/shelves", params={"store_id": store["id"]}).json(), [shelf])
        self.assertEqual(self.client.post("/shelves", json={"store_id": 999, "name": "Missing"}).status_code, 404)
        self.assertEqual(self.client.delete(f"/stores/{store['id']}").status_code, 204)
        self.assertEqual(self.client.get("/audits", params={"shelf_id": shelf["id"]}).status_code, 404)

    def test_audit_validation_and_visible_counts(self):
        store = self.client.post("/stores", json={"name": "Main", "location": "Town"}).json()
        shelf = self.client.post("/shelves", json={"store_id": store["id"], "name": "Drinks"}).json()
        image = "data:image/png;base64," + base64.b64encode(b"\x89PNG\r\n\x1a\nexample").decode()
        payload = {"shelf_id": shelf["id"], "image": image}
        self.assertEqual(self.client.post("/audits", json={**payload, "image": "bad"}).status_code, 422)
        with patch.dict(os.environ, {"OPENAI_API_KEY": ""}):
            self.assertEqual(self.client.post("/audits", json=payload).status_code, 503)
        message = SimpleNamespace(content='{"products":[{"product":"Water","count":3}]}')
        completion = SimpleNamespace(choices=[SimpleNamespace(message=message)])
        with patch.dict(os.environ, {"OPENAI_API_KEY": "test-key"}, clear=False), \
             patch.object(main, "OpenAI") as client:
            client.return_value.chat.completions.create.return_value = completion
            response = self.client.post("/audits", json=payload)
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["counts"], [{"product": "Water", "count": 3}])
        self.assertEqual(self.client.get("/audits", params={"shelf_id": shelf["id"]}).json(), [response.json()])
        self.client.delete(f"/shelves/{shelf['id']}")
        with main.db() as connection:
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM audits").fetchone()[0], 0)


if __name__ == "__main__":
    unittest.main()
