import json
import unittest
from unittest.mock import patch

from connectors.openfda import fetch_recalls


class _Response:
    def __init__(self, payload):
        self._payload = payload

    def raise_for_status(self):
        return None

    def json(self):
        return self._payload


class OpenFDARecallProductTypeTests(unittest.TestCase):
    @patch("connectors.openfda.time.sleep", return_value=None)
    @patch("connectors.openfda.requests.get")
    def test_fetches_drug_and_device_recalls_and_deduplicates(self, mock_get, _mock_sleep):
        drug = {
            "recall_number": "D-100",
            "classification": "Class II",
            "recall_initiation_date": "20260102",
            "product_description": "Drug product",
            "reason_for_recall": "Reason",
            "status": "Ongoing",
        }
        device = {
            "recall_number": "Z-200",
            "classification": "Class I",
            "recall_initiation_date": "20260304",
            "product_description": "Medical device",
            "reason_for_recall": "Reason",
            "status": "Completed",
        }
        mock_get.side_effect = [
            _Response({"results": [drug], "meta": {"results": {"total": 1}}}),
            _Response({"results": [device], "meta": {"results": {"total": 1}}}),
        ]

        records = fetch_recalls("Johnson & Johnson", limit=100)

        self.assertEqual({record["recall_number"] for record in records}, {"D-100", "Z-200"})
        self.assertEqual(
            {json.loads(record["raw_json"])["_wtp_product_type"] for record in records},
            {"drug", "device"},
        )
        self.assertEqual(mock_get.call_count, 2)

    def test_rejects_unknown_product_type(self):
        with self.assertRaises(ValueError):
            fetch_recalls("Johnson & Johnson", product_types=("vaccine",))


if __name__ == "__main__":
    unittest.main()
