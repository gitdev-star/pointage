"""Unit tests for app/devices/zk_reader.py (moved from the root tests/unit/test_late_report_and_zk.py)."""

from datetime import datetime
from unittest.mock import AsyncMock, MagicMock, patch
import pytest


# ═══════════════════════════════════════════════════════════════════════════════
# zk_reader — unit tests (all ZK hardware mocked)
# ═══════════════════════════════════════════════════════════════════════════════

class TestZKReaderInit:
    @patch("app.devices.zk_reader.ZK")
    def test_default_port_and_timeout(self, mock_zk_cls):
        from app.devices.zk_reader import ZKReader
        reader = ZKReader("192.168.1.10")
        assert reader.device_ip == "192.168.1.10"
        assert reader.device_port == 4370
        assert reader.timeout == 10
        assert reader.connection is None
        assert reader.consecutive_errors == 0

    @patch("app.devices.zk_reader.ZK")
    def test_custom_port_and_timeout(self, mock_zk_cls):
        from app.devices.zk_reader import ZKReader
        reader = ZKReader("10.0.0.1", device_port=9999, timeout=30)
        assert reader.device_port == 9999
        assert reader.timeout == 30


class TestZKReaderConnect:
    @patch("app.devices.zk_reader.ZK")
    @pytest.mark.asyncio
    async def test_connect_success(self, mock_zk_cls):
        from app.devices.zk_reader import ZKReader
        mock_conn = MagicMock()
        mock_zk_cls.return_value.connect.return_value = mock_conn

        reader = ZKReader("192.168.1.10")
        await reader.connect()

        assert reader.connection is mock_conn

    @patch("app.devices.zk_reader.ZK")
    @pytest.mark.asyncio
    async def test_connect_skips_if_already_connected(self, mock_zk_cls):
        from app.devices.zk_reader import ZKReader
        reader = ZKReader("192.168.1.10")
        reader.connection = MagicMock()  # already connected

        await reader.connect()
        mock_zk_cls.return_value.connect.assert_not_called()

    @patch("app.devices.zk_reader.ZK")
    @pytest.mark.asyncio
    async def test_connect_raises_on_failure(self, mock_zk_cls):
        from app.devices.zk_reader import ZKReader
        mock_zk_cls.return_value.connect.side_effect = Exception("Timeout")

        reader = ZKReader("192.168.1.10")
        with pytest.raises(RuntimeError, match="Connection failed"):
            await reader.connect()

        assert reader.connection is None


class TestZKReaderDisconnect:
    @patch("app.devices.zk_reader.ZK")
    @pytest.mark.asyncio
    async def test_disconnect_calls_device_disconnect(self, mock_zk_cls):
        from app.devices.zk_reader import ZKReader
        mock_conn = MagicMock()
        reader = ZKReader("192.168.1.10")
        reader.connection = mock_conn

        await reader.disconnect()

        mock_conn.disconnect.assert_called_once()
        assert reader.connection is None

    @patch("app.devices.zk_reader.ZK")
    @pytest.mark.asyncio
    async def test_disconnect_noop_when_not_connected(self, mock_zk_cls):
        from app.devices.zk_reader import ZKReader
        reader = ZKReader("192.168.1.10")
        # Should not raise
        await reader.disconnect()
        assert reader.connection is None

    @patch("app.devices.zk_reader.ZK")
    @pytest.mark.asyncio
    async def test_disconnect_swallows_device_exception(self, mock_zk_cls):
        from app.devices.zk_reader import ZKReader
        mock_conn = MagicMock()
        mock_conn.disconnect.side_effect = Exception("Device error")
        reader = ZKReader("192.168.1.10")
        reader.connection = mock_conn

        # Should not raise
        await reader.disconnect()
        assert reader.connection is None


class TestZKReaderForceReset:
    @patch("app.devices.zk_reader.ZK")
    @pytest.mark.asyncio
    async def test_force_reset_clears_connection_and_errors(self, mock_zk_cls):
        from app.devices.zk_reader import ZKReader
        mock_conn = MagicMock()
        reader = ZKReader("192.168.1.10")
        reader.connection = mock_conn
        reader.consecutive_errors = 5

        await reader.force_reset()

        assert reader.connection is None
        assert reader.consecutive_errors == 0


class TestZKReaderFetchAttendanceLogs:
    @patch("app.devices.zk_reader.ZK")
    @pytest.mark.asyncio
    async def test_returns_filtered_logs_by_year(self, mock_zk_cls):
        from app.devices.zk_reader import ZKReader, YEAR_CUTOFF

        old_log = MagicMock()
        old_log.timestamp = datetime(YEAR_CUTOFF - 1, 12, 31, 8, 0)
        new_log = MagicMock()
        new_log.timestamp = datetime(YEAR_CUTOFF, 1, 5, 8, 0)

        mock_conn = MagicMock()
        mock_zk_cls.return_value.connect.return_value = mock_conn
        mock_zk_cls.return_value.get_attendance.return_value = [old_log, new_log]

        reader = ZKReader("192.168.1.10")
        await reader.connect()
        logs = await reader.fetch_attendance_logs()

        assert new_log in logs
        assert old_log not in logs

    @patch("app.devices.zk_reader.ZK")
    @pytest.mark.asyncio
    async def test_logs_returned_latest_first(self, mock_zk_cls):
        from app.devices.zk_reader import ZKReader, YEAR_CUTOFF

        log1 = MagicMock()
        log1.timestamp = datetime(YEAR_CUTOFF, 1, 1, 8, 0)
        log2 = MagicMock()
        log2.timestamp = datetime(YEAR_CUTOFF, 1, 5, 8, 0)

        mock_conn = MagicMock()
        mock_zk_cls.return_value.connect.return_value = mock_conn
        # Device returns oldest first
        mock_zk_cls.return_value.get_attendance.return_value = [log1, log2]

        reader = ZKReader("192.168.1.10")
        await reader.connect()
        logs = await reader.fetch_attendance_logs()

        # After reversed(), log2 (Jan 5) should come before log1 (Jan 1)
        assert logs.index(log2) < logs.index(log1)

    @patch("app.devices.zk_reader.ZK")
    @pytest.mark.asyncio
    async def test_resets_consecutive_errors_on_success(self, mock_zk_cls):
        from app.devices.zk_reader import ZKReader, YEAR_CUTOFF

        log = MagicMock()
        log.timestamp = datetime(YEAR_CUTOFF, 1, 5, 8, 0)
        mock_conn = MagicMock()
        mock_zk_cls.return_value.connect.return_value = mock_conn
        mock_zk_cls.return_value.get_attendance.return_value = [log]

        reader = ZKReader("192.168.1.10")
        reader.consecutive_errors = 2
        await reader.connect()
        await reader.fetch_attendance_logs()

        assert reader.consecutive_errors == 0

    @patch("app.devices.zk_reader.ZK")
    @pytest.mark.asyncio
    async def test_auto_connects_when_not_connected(self, mock_zk_cls):
        from app.devices.zk_reader import ZKReader, YEAR_CUTOFF

        log = MagicMock()
        log.timestamp = datetime(YEAR_CUTOFF, 1, 5, 8, 0)
        mock_conn = MagicMock()
        mock_zk_cls.return_value.connect.return_value = mock_conn
        mock_zk_cls.return_value.get_attendance.return_value = [log]

        reader = ZKReader("192.168.1.10")
        # Don't call connect() first
        await reader.fetch_attendance_logs()

        mock_zk_cls.return_value.connect.assert_called_once()

    @patch("app.devices.zk_reader.ZK")
    @pytest.mark.asyncio
    async def test_increments_errors_and_raises_on_failure(self, mock_zk_cls):
        from app.devices.zk_reader import ZKReader

        mock_conn = MagicMock()
        mock_zk_cls.return_value.connect.return_value = mock_conn
        mock_zk_cls.return_value.get_attendance.side_effect = Exception("Read error")

        reader = ZKReader("192.168.1.10")
        await reader.connect()

        with pytest.raises(Exception, match="Read error"):
            await reader.fetch_attendance_logs()

        assert reader.consecutive_errors == 1

    @patch("app.devices.zk_reader.ZK")
    @pytest.mark.asyncio
    async def test_force_cleanup_after_3_consecutive_errors(self, mock_zk_cls):
        from app.devices.zk_reader import ZKReader

        mock_conn = MagicMock()
        mock_zk_cls.return_value.connect.return_value = mock_conn
        mock_zk_cls.return_value.get_attendance.side_effect = Exception("Read error")

        reader = ZKReader("192.168.1.10")
        reader.consecutive_errors = 2
        await reader.connect()

        with pytest.raises(Exception):
            await reader.fetch_attendance_logs()

        # After 3rd error → force cleanup → connection = None, errors = 0
        assert reader.connection is None
        assert reader.consecutive_errors == 0

    @patch("app.devices.zk_reader.ZK")
    @pytest.mark.asyncio
    async def test_handles_empty_attendance(self, mock_zk_cls):
        from app.devices.zk_reader import ZKReader

        mock_conn = MagicMock()
        mock_zk_cls.return_value.connect.return_value = mock_conn
        mock_zk_cls.return_value.get_attendance.return_value = []

        reader = ZKReader("192.168.1.10")
        await reader.connect()
        logs = await reader.fetch_attendance_logs()

        assert logs == []

    @patch("app.devices.zk_reader.ZK")
    @pytest.mark.asyncio
    async def test_handles_none_attendance(self, mock_zk_cls):
        from app.devices.zk_reader import ZKReader

        mock_conn = MagicMock()
        mock_zk_cls.return_value.connect.return_value = mock_conn
        mock_zk_cls.return_value.get_attendance.return_value = None

        reader = ZKReader("192.168.1.10")
        await reader.connect()
        logs = await reader.fetch_attendance_logs()

        assert logs == []


class TestZKReaderProcessLogs:
    @patch("app.devices.zk_reader.ZK")
    @pytest.mark.asyncio
    async def test_returns_zero_when_no_logs(self, mock_zk_cls):
        from app.devices.zk_reader import ZKReader

        mock_conn = MagicMock()
        mock_zk_cls.return_value.connect.return_value = mock_conn
        mock_zk_cls.return_value.get_attendance.return_value = []

        reader = ZKReader("192.168.1.10")
        await reader.connect()

        db = AsyncMock()
        result = await reader.process_logs(db)
        assert result == 0

    @patch("app.devices.zk_reader.ZK")
    @pytest.mark.asyncio
    async def test_inserts_valid_logs(self, mock_zk_cls):
        from app.devices.zk_reader import ZKReader, YEAR_CUTOFF

        ts = datetime(YEAR_CUTOFF, 1, 5, 8, 30)
        log = MagicMock()
        log.user_id = "000042"
        log.timestamp = ts
        log.uid = 12345

        mock_conn = MagicMock()
        mock_zk_cls.return_value.connect.return_value = mock_conn
        mock_zk_cls.return_value.get_attendance.return_value = [log]

        reader = ZKReader("192.168.1.10")
        await reader.connect()

        db = AsyncMock()
        # db.execute() is awaited for the watermark query too — its
        # result must expose a plain (sync) .scalar(), not another
        # AsyncMock, or the datetime comparison against it blows up.
        watermark_result = MagicMock()
        watermark_result.scalar.return_value = None
        db.execute.return_value = watermark_result

        with patch("app.devices.zk_reader.insert") as mock_insert:
            mock_stmt = MagicMock()
            mock_insert.return_value.values.return_value = mock_stmt
            mock_stmt.on_conflict_do_nothing.return_value = mock_stmt

            result = await reader.process_logs(db)

        assert result > 0
        db.execute.assert_called()
        db.commit.assert_called()

    @patch("app.devices.zk_reader.ZK")
    @pytest.mark.asyncio
    async def test_generates_uid_when_none(self, mock_zk_cls):
        """When log.uid is None, uid is synthesized from user_id + timestamp."""
        from app.devices.zk_reader import ZKReader, YEAR_CUTOFF

        ts = datetime(YEAR_CUTOFF, 1, 5, 8, 30)
        log = MagicMock()
        log.user_id = "42"
        log.timestamp = ts
        log.uid = None  # triggers synthetic uid path

        mock_conn = MagicMock()
        mock_zk_cls.return_value.connect.return_value = mock_conn
        mock_zk_cls.return_value.get_attendance.return_value = [log]

        reader = ZKReader("192.168.1.10")
        await reader.connect()

        db = AsyncMock()
        watermark_result = MagicMock()
        watermark_result.scalar.return_value = None
        db.execute.return_value = watermark_result

        with patch("app.devices.zk_reader.insert") as mock_insert:
            mock_stmt = MagicMock()
            mock_insert.return_value.values.return_value = mock_stmt
            mock_stmt.on_conflict_do_nothing.return_value = mock_stmt
            result = await reader.process_logs(db)

        assert result > 0

    @patch("app.devices.zk_reader.ZK")
    @pytest.mark.asyncio
    async def test_rollback_on_db_error(self, mock_zk_cls):
        from app.devices.zk_reader import ZKReader, YEAR_CUTOFF

        ts = datetime(YEAR_CUTOFF, 1, 5, 8, 30)
        log = MagicMock()
        log.user_id = "42"
        log.timestamp = ts
        log.uid = 99

        mock_conn = MagicMock()
        mock_zk_cls.return_value.connect.return_value = mock_conn
        mock_zk_cls.return_value.get_attendance.return_value = [log]

        reader = ZKReader("192.168.1.10")
        await reader.connect()

        db = AsyncMock()
        db.execute.side_effect = Exception("DB error")

        with patch("app.devices.zk_reader.insert"):
            result = await reader.process_logs(db)

        assert result == 0
        db.rollback.assert_called_once()

    @patch("app.devices.zk_reader.ZK")
    @pytest.mark.asyncio
    async def test_skips_bad_log_entries(self, mock_zk_cls):
        """Logs that raise during processing are skipped gracefully."""
        from app.devices.zk_reader import ZKReader, YEAR_CUTOFF

        bad_log = MagicMock()
        bad_log.user_id = "NOT_AN_INT"   # will raise ValueError on int()
        bad_log.timestamp = datetime(YEAR_CUTOFF, 1, 5, 8, 30)

        mock_conn = MagicMock()
        mock_zk_cls.return_value.connect.return_value = mock_conn
        mock_zk_cls.return_value.get_attendance.return_value = [bad_log]

        reader = ZKReader("192.168.1.10")
        await reader.connect()

        db = AsyncMock()
        result = await reader.process_logs(db)
        # No valid rows → 0, no crash
        assert result == 0
