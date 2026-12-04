import os
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import aurora_db
import pg8000.dbapi


class AuroraConnectionTests(unittest.TestCase):
    def test_retries_gateway_network_close_before_any_query(self):
        connection = Mock()
        rds = Mock()
        rds.generate_db_auth_token.return_value = "synthetic-token"
        with patch.dict(os.environ, {"AURORA_HOST": "synthetic.example"}), \
                patch.object(aurora_db, "_RDS", rds), \
                patch("pg8000.dbapi.connect", side_effect=[pg8000.dbapi.InterfaceError("network error"), connection]) as connect:
            self.assertIs(aurora_db.connect(), connection)
        self.assertEqual([c.kwargs["timeout"] for c in connect.call_args_list], [20, 5])
        self.assertTrue(connect.call_args.kwargs["ssl_context"].check_hostname)
        connection.cursor.assert_not_called()

    def test_does_not_retry_authentication_or_sql_errors(self):
        rds = Mock()
        rds.generate_db_auth_token.return_value = "synthetic-token"
        with patch.dict(os.environ, {"AURORA_HOST": "synthetic.example"}), \
                patch.object(aurora_db, "_RDS", rds), \
                patch("pg8000.dbapi.connect", side_effect=pg8000.dbapi.DatabaseError("synthetic-auth-error")) as connect:
            with self.assertRaises(pg8000.dbapi.DatabaseError):
                aurora_db.connect()
        self.assertEqual(connect.call_count, 1)
