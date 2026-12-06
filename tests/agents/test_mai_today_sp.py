"""Mai: "hoje" é a data de São Paulo, não a do servidor em UTC (log_watch à noite caía no dia seguinte)."""

from datetime import date, datetime, timezone
from unittest.mock import patch

from agents.mai import tools as M


def test_today_sp_usa_o_fuso_de_sao_paulo():
    # 02:30 UTC de 07/12 ainda é 23:30 de 06/12 em São Paulo
    class _Fake(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 12, 7, 2, 30, tzinfo=timezone.utc).astimezone(tz)

    with patch.object(M, "datetime", _Fake):
        assert M._today_sp() == date(2026, 12, 6)
