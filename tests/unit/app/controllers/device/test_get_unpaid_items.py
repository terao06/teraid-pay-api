"""未払い注文明細取得のトランザクションと例外変換を検証する。"""

from contextlib import nullcontext
from unittest.mock import Mock, patch

import pytest
from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.controllers.device_controller import DeviceController
from app.core.exceptions.custom_exception import (
    DeviceCheckoutConflictException,
    UnauthorizedException,
    VisitSessionNotFoundException,
)
from app.core.exceptions.message import (
    DEVICE_AUTHENTICATION_FAILED_ERROR,
    DEVICE_CHECKOUT_PROCESSING_ERROR,
    SERVER_ERROR,
    VISIT_SESSION_NOT_FOUND_ERROR,
)
from app.models.responses.device_unpaid_items_response import DeviceUnpaidItemsResponse


DEVICE_UUID = "90100100-0000-4000-8000-000000901001"
VISIT_ID = 902006


@pytest.fixture()
def unpaid_items_dependencies():
    """MySQLセッションと未払い注文明細取得サービスを差し替える。

    Yields:
        セッションとサービスメソッドのモック。
    """
    session = Mock(spec=Session)
    session.info = {}
    with (
        patch("app.middlewares.transaction.get_mysql_db") as mysql,
        patch("app.controllers.device_controller.DeviceOrderService") as service,
    ):
        mysql.return_value.get_session.return_value = nullcontext(session)
        yield session, service.return_value.get_unpaid_items


class TestGetUnpaidItems:
    """同一スナップショットでの参照とHTTP例外への変換を確認する。

    Args:
        なし。

    Returns:
        なし。
    """

    def test_reads_in_repeatable_read_and_commits(self, unpaid_items_dependencies) -> None:
        """参照前に分離レベルを設定し、成功時はコミットする。

        Args:
            unpaid_items_dependencies: セッションとサービスのモック。

        Returns:
            なし。
        """
        session, service = unpaid_items_dependencies
        expected = DeviceUnpaidItemsResponse(orders=[])

        def read_items(*_args):
            """サービス呼び出し時点で分離レベルと未コミットを確認する。"""
            session.connection.assert_called_once_with(execution_options={"isolation_level": "REPEATABLE READ"})
            session.commit.assert_not_called()
            return expected

        service.side_effect = read_items
        result = DeviceController().get_unpaid_items(device_uuid=DEVICE_UUID, visit_session_id=VISIT_ID)

        assert result == expected
        service.assert_called_once_with(session, DEVICE_UUID, VISIT_ID)
        session.commit.assert_called_once_with()
        session.rollback.assert_not_called()

    @pytest.mark.parametrize(("error", "status", "message", "headers"), [
        (UnauthorizedException(), 401, DEVICE_AUTHENTICATION_FAILED_ERROR, {"WWW-Authenticate": "Bearer"}),
        (VisitSessionNotFoundException(), 404, VISIT_SESSION_NOT_FOUND_ERROR, None),
        (DeviceCheckoutConflictException(DEVICE_CHECKOUT_PROCESSING_ERROR), 409, DEVICE_CHECKOUT_PROCESSING_ERROR, None),
        (RuntimeError("read failure"), 500, SERVER_ERROR, None),
    ])
    def test_translates_errors_and_rolls_back(self, unpaid_items_dependencies, error, status, message, headers) -> None:
        """サービスの例外を公開HTTP応答に変換し、トランザクションをロールバックする。

        Args:
            unpaid_items_dependencies: セッションとサービスのモック。
            error: サービスが送出する例外。
            status: 期待するHTTPステータス。
            message: 期待する公開エラーメッセージ。
            headers: 期待する公開レスポンスヘッダー。

        Returns:
            なし。
        """
        session, service = unpaid_items_dependencies
        service.side_effect = error

        with pytest.raises(HTTPException) as result:
            DeviceController().get_unpaid_items(device_uuid=DEVICE_UUID, visit_session_id=VISIT_ID)

        assert result.value.status_code == status
        assert result.value.detail["message"] == message
        assert result.value.headers == headers
        session.commit.assert_not_called()
        session.rollback.assert_called_once_with()
