"""未払い注文明細取得に使う端末・来店セッションのDB参照を検証する。"""

import pytest
from sqlalchemy.orm import Session

from app.models.mysql.visit_session import VisitSessionStatus
from app.repositories.mysql.device_order_repository import DeviceOrderRepository


@pytest.mark.usefixtures("insert_device_checkout_data", "insert_device_order_history_data")
class TestGetUnpaidItemsSession:
    """端末の有効状態と来店セッションの所有者・状態を確認する。

    Args:
        なし。

    Returns:
        なし。
    """

    @pytest.mark.parametrize(("device_id", "visit_id", "expected"), [
        (901001, 902006, (9101, VisitSessionStatus.ACTIVE)),
        (901001, 902002, (9101, VisitSessionStatus.CLOSED)),
        (901002, 902003, (9101, VisitSessionStatus.CHECKOUT_PROCESSING)),
        (901002, 902006, (9101, None)),
        (901001, 892001, (9101, None)),
        (901001, 902099, (9101, None)),
        (901005, 902006, None),
        (901099, 902006, None),
        (891004, 892001, None),
        (891005, 892001, None),
        (891006, 892001, None),
    ])
    def test_returns_only_eligible_device_and_owned_session(
        self, mysql_session: Session, device_id: int, visit_id: int, expected: tuple | None
    ) -> None:
        """利用可能な端末と所有するセッションだけを参照結果に含める。

        Args:
            mysql_session: テスト用MySQLセッション。
            device_id: 認証に使う端末ID。
            visit_id: 参照対象の来店セッションID。
            expected: 店舗IDと状態、または利用できない端末を示すNone。

        Returns:
            なし。
        """
        uuid = f"{device_id}00-0000-4000-8000-{device_id:012}"

        assert DeviceOrderRepository().get_unpaid_items_session(mysql_session, uuid, visit_id) == expected
