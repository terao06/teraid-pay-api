"""未払い注文明細取得APIの入力、認証とDB参照結果を検証する。"""

from unittest.mock import patch

import pytest
from sqlalchemy import func, select

from app.core.config.device_auth import DeviceAuthConfig
from app.core.exceptions.message import (
    DEVICE_AUTHENTICATION_FAILED_ERROR,
    DEVICE_CHECKOUT_PROCESSING_ERROR,
    VISIT_SESSION_NOT_FOUND_ERROR,
)
from app.core.utils.device_auth import DeviceAuthUtil
from app.models.mysql.menu_checkout import MenuCheckout
from app.models.responses.device_unpaid_items_response import DeviceUnpaidItemsResponse


PATH = "/device/visit-sessions/{visit_id}/unpaid-items"
AUTH = DeviceAuthConfig("test-device-jwt-secret-at-least-32-characters", 300)


def _headers(device_id: int = 901001) -> dict[str, str]:
    """指定したテスト端末のアクセストークンをBearerヘッダーに設定する。"""
    uuid = f"{device_id}00-0000-4000-8000-{device_id:012}"
    return {"Authorization": f"Bearer {DeviceAuthUtil.create_access_token(uuid, AUTH)}"}


class TestGetUnpaidItems:
    """未払い注文明細のHTTP契約と端末・セッションの境界を確認する。

    Args:
        なし。

    Returns:
        なし。
    """

    @pytest.mark.parametrize("visit_id", ["0", "-1", "abc", "9223372036854775808"])
    def test_rejects_invalid_session_id_before_mysql(self, client, visit_id) -> None:
        """IDの形式・範囲の不正をDB接続前に拒否する。

        Args:
            client: HTTPテストクライアント。
            visit_id: 無効な来店セッションIDの表記。

        Returns:
            なし。
        """
        with patch("app.middlewares.transaction.get_mysql_db") as mysql:
            response = client.get(PATH.format(visit_id=visit_id), headers=_headers())

        assert response.status_code == 422
        mysql.assert_not_called()

    @pytest.mark.parametrize("headers", [{}, {"Authorization": "Bearer invalid"}])
    def test_requires_a_valid_device_token_before_mysql(self, client, headers) -> None:
        """トークンが未指定または無効の場合に認証エラーを返す。

        Args:
            client: HTTPテストクライアント。
            headers: トークン未指定または無効なリクエストヘッダー。

        Returns:
            なし。
        """
        with (
            patch("app.dependencies.device_auth.get_device_auth_config", return_value=AUTH),
            patch("app.middlewares.transaction.get_mysql_db") as mysql,
        ):
            response = client.get(PATH.format(visit_id=902006), headers=headers)

        assert response.status_code == 401
        assert response.headers["WWW-Authenticate"] == "Bearer"
        mysql.assert_not_called()

    def test_accepts_maximum_bigint_and_disables_cache(self, client) -> None:
        """符号付きBIGINTの上限IDを受け付け、再利用不可の成功応答を返す。

        Args:
            client: HTTPテストクライアント。

        Returns:
            なし。
        """
        with (
            patch("app.dependencies.device_auth.get_device_auth_config", return_value=AUTH),
            patch(
                "app.endpoints.device.DeviceController.get_unpaid_items",
                return_value=DeviceUnpaidItemsResponse(orders=[]),
            ) as get_items,
        ):
            response = client.get(PATH.format(visit_id=9223372036854775807), headers=_headers())

        get_items.assert_called_once_with(
            device_uuid="90100100-0000-4000-8000-000000901001", visit_session_id=9223372036854775807
        )
        assert response.status_code == 200
        assert response.headers["Cache-Control"] == "no-store"
        assert response.json() == {"orders": []}

    @pytest.mark.usefixtures("insert_device_checkout_data")
    def test_with_db_returns_partial_quantities_without_creating_checkout(self, client_with_db, mysql_session) -> None:
        """支払済み数量だけを差し引き、GETで会計レコードを作成しない。

        Args:
            client_with_db: 実DBを使うHTTPテストクライアント。
            mysql_session: 会計レコード数を確認するMySQLセッション。

        Returns:
            なし。
        """
        count = select(func.count()).select_from(MenuCheckout).where(MenuCheckout.visit_session_id == 902006)
        before = mysql_session.scalar(count)
        mysql_session.rollback()

        response = client_with_db.get(PATH.format(visit_id=902006), headers=_headers())

        assert response.status_code == 200
        assert response.headers["Cache-Control"] == "no-store"
        assert response.json() == {"orders": [{
            "menu_order_id": 903011,
            "token_symbol": "JPYC",
            "items": [{
                "menu_order_item_id": 907005,
                "menu_item_name": "一部支払済みのカレー",
                "unpaid_quantity": 2,
                "options": [{
                    "option_group_name": "注文時のトッピング",
                    "option_name": "注文時のソース",
                    "option_quantity": 2,
                }],
            }],
        }]}
        assert mysql_session.scalar(count) == before

    @pytest.mark.usefixtures("insert_device_checkout_data")
    @pytest.mark.parametrize(("device_id", "visit_id", "expected"), [
        (901001, 902001, [(903001, "JPYC"), (903002, "JPYC")]),
        (901004, 902005, [(903007, "OTHER"), (903006, "JPYC")]),
    ])
    def test_with_db_returns_eligible_orders_and_their_own_tokens(
        self, client_with_db, device_id, visit_id, expected
    ) -> None:
        """未払い・決済失敗の注文に絞り、異なる通貨の明細も注文ごとに返す。

        Args:
            client_with_db: 実DBを使うHTTPテストクライアント。
            device_id: 認証に使う端末ID。
            visit_id: 参照対象の来店セッションID。
            expected: 期待する注文IDと通貨の組み合わせ。

        Returns:
            なし。
        """
        response = client_with_db.get(PATH.format(visit_id=visit_id), headers=_headers(device_id))

        assert response.status_code == 200
        assert [(order["menu_order_id"], order["token_symbol"]) for order in response.json()["orders"]] == expected

    @pytest.mark.usefixtures("insert_device_checkout_data")
    def test_with_db_returns_empty_orders_for_active_session_without_unpaid_items(self, client_with_db) -> None:
        """注文受付中のセッションで未払い明細がなければ空配列を返す。

        Args:
            client_with_db: 実DBを使うHTTPテストクライアント。

        Returns:
            なし。
        """
        response = client_with_db.get(PATH.format(visit_id=902004), headers=_headers(901003))

        assert response.status_code == 200
        assert response.json() == {"orders": []}

    @pytest.mark.usefixtures("insert_device_checkout_data")
    @pytest.mark.parametrize(("device_id", "visit_id", "status", "message"), [
        (901005, 902006, 401, DEVICE_AUTHENTICATION_FAILED_ERROR),
        (901001, 902002, 404, VISIT_SESSION_NOT_FOUND_ERROR),
        (901002, 902006, 404, VISIT_SESSION_NOT_FOUND_ERROR),
        (901001, 902099, 404, VISIT_SESSION_NOT_FOUND_ERROR),
        (901002, 902003, 409, DEVICE_CHECKOUT_PROCESSING_ERROR),
    ])
    def test_with_db_rejects_unavailable_sessions_or_devices(
        self, client_with_db, device_id, visit_id, status, message
    ) -> None:
        """端末の利用可否、セッションの所有者と現在の状態を確認する。

        Args:
            client_with_db: 実DBを使うHTTPテストクライアント。
            device_id: 認証に使う端末ID。
            visit_id: 参照対象の来店セッションID。
            status: 期待するHTTPステータス。
            message: 期待する公開エラーメッセージ。

        Returns:
            なし。
        """
        response = client_with_db.get(PATH.format(visit_id=visit_id), headers=_headers(device_id))

        assert response.status_code == status
        assert response.json()["detail"]["message"] == message
        if status == 401:
            assert response.headers["WWW-Authenticate"] == "Bearer"
