"""未払い注文明細取得の対象判定とレスポンスの組み立てを検証する。"""

from unittest.mock import Mock, patch

import pytest
from sqlalchemy.orm import Session

from app.core.exceptions.custom_exception import (
    DeviceCheckoutConflictException,
    UnauthorizedException,
    VisitSessionNotFoundException,
)
from app.models.mysql.menu_order import MenuOrder
from app.models.mysql.menu_order_item import MenuOrderItem
from app.models.mysql.menu_order_item_option import MenuOrderItemOption
from app.models.mysql.visit_session import VisitSessionStatus
from app.services.device_order_service import DeviceOrderService


DEVICE_UUID = "90100100-0000-4000-8000-000000901001"
VISIT_ID = 902006
STORE_ID = 9101


class TestGetUnpaidItems:
    """未払い数量と端末・来店セッションの条件を確認する。

    Args:
        なし。

    Returns:
        なし。
    """

    @pytest.mark.parametrize(("context", "error"), [
        (None, UnauthorizedException),
        ((STORE_ID, None), VisitSessionNotFoundException),
        ((STORE_ID, VisitSessionStatus.CLOSED), VisitSessionNotFoundException),
        ((STORE_ID, VisitSessionStatus.CHECKOUT_PROCESSING), DeviceCheckoutConflictException),
    ])
    def test_rejects_unavailable_context_before_reading_orders(self, context, error) -> None:
        """利用できない端末またはセッションの注文明細を参照しない。

        Args:
            context: リポジトリが返す端末と来店セッションの情報。
            error: 期待する業務例外。

        Returns:
            なし。
        """
        session = Mock(spec=Session)
        with patch("app.services.device_order_service.DeviceOrderRepository") as repository:
            repo = repository.return_value
            repo.get_unpaid_items_session.return_value = context

            with pytest.raises(error):
                DeviceOrderService().get_unpaid_items(session, DEVICE_UUID, VISIT_ID)

        repo.get_unpaid_items_session.assert_called_once_with(session, DEVICE_UUID, VISIT_ID)
        repo.get_checkout_orders.assert_not_called()
        repo.get_paid_checkout_quantities.assert_not_called()

    def test_returns_saved_options_and_only_remaining_quantities(self) -> None:
        """結合行を明細ごとにまとめ、支払済み数量を引いて残りを返す。

        Returns:
            なし。
        """
        first_order = MenuOrder(menu_order_id=1, token_symbol="JPYC")
        second_order = MenuOrder(menu_order_id=2, token_symbol="USDC")
        partial = MenuOrderItem(menu_order_item_id=11, menu_item_name="カレー", quantity=4)
        covered = MenuOrderItem(menu_order_item_id=12, menu_item_name="サラダ", quantity=1)
        unpaid = MenuOrderItem(menu_order_item_id=21, menu_item_name="ドリンク", quantity=1)
        sauce = MenuOrderItemOption(option_group_name="トッピング", option_name="ソース", option_quantity=2)
        cheese = MenuOrderItemOption(option_group_name="トッピング", option_name="チーズ", option_quantity=1)
        session = Mock(spec=Session)
        with patch("app.services.device_order_service.DeviceOrderRepository") as repository:
            repo = repository.return_value
            repo.get_unpaid_items_session.return_value = (STORE_ID, VisitSessionStatus.ACTIVE)
            repo.get_checkout_orders.return_value = [
                (first_order, partial, sauce),
                (first_order, partial, cheese),
                (first_order, covered, None),
                (second_order, unpaid, None),
            ]
            repo.get_paid_checkout_quantities.return_value = {11: 2, 12: 1}

            result = DeviceOrderService().get_unpaid_items(session, DEVICE_UUID, VISIT_ID)

        repo.get_checkout_orders.assert_called_once_with(session, STORE_ID, VISIT_ID)
        repo.get_paid_checkout_quantities.assert_called_once_with(session, VISIT_ID)
        assert result.model_dump() == {"orders": [
            {"menu_order_id": 1, "token_symbol": "JPYC", "items": [{
                "menu_order_item_id": 11, "menu_item_name": "カレー", "unpaid_quantity": 2,
                "options": [
                    {"option_group_name": "トッピング", "option_name": "ソース", "option_quantity": 2},
                    {"option_group_name": "トッピング", "option_name": "チーズ", "option_quantity": 1},
                ],
            }]},
            {"menu_order_id": 2, "token_symbol": "USDC", "items": [{
                "menu_order_item_id": 21, "menu_item_name": "ドリンク", "unpaid_quantity": 1, "options": [],
            }]},
        ]}

    def test_omits_orders_without_remaining_items(self) -> None:
        """全数量支払済みの注文と商品明細のない注文は一覧から除く。

        Returns:
            なし。
        """
        order = MenuOrder(menu_order_id=1, token_symbol="JPYC")
        item = MenuOrderItem(menu_order_item_id=11, menu_item_name="サラダ", quantity=1)
        empty_order = MenuOrder(menu_order_id=2, token_symbol="JPYC")
        with patch("app.services.device_order_service.DeviceOrderRepository") as repository:
            repo = repository.return_value
            repo.get_unpaid_items_session.return_value = (STORE_ID, VisitSessionStatus.ACTIVE)
            repo.get_checkout_orders.return_value = [(order, item, None), (empty_order, None, None)]
            repo.get_paid_checkout_quantities.return_value = {11: 1}

            result = DeviceOrderService().get_unpaid_items(Mock(spec=Session), DEVICE_UUID, VISIT_ID)

        assert result.orders == []
