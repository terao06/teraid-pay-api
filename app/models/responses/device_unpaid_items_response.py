"""別会計で選択できる未払い注文明細のレスポンスを定義する。"""

from pydantic import BaseModel


class DeviceUnpaidItemOptionResponse(BaseModel):
    """注文時に選んだオプションを表す。

    Args:
        option_group_name: 注文時のオプショングループ名。
        option_name: 注文時のオプション名。
        option_quantity: 商品1個当たりのオプション数量。

    Returns:
        別会計の選択画面で表示するオプション明細。
    """

    option_group_name: str
    option_name: str
    option_quantity: int


class DeviceUnpaidItemResponse(BaseModel):
    """別会計で支払える注文明細を表す。

    Args:
        menu_order_item_id: 会計作成で指定する注文明細ID。
        menu_item_name: 注文時の商品名。
        unpaid_quantity: この明細で未払いの数量。
        options: 注文時に選択したオプション。

    Returns:
        未払い数量が正の注文明細。
    """

    menu_order_item_id: int
    menu_item_name: str
    unpaid_quantity: int
    options: list[DeviceUnpaidItemOptionResponse]


class DeviceUnpaidOrderResponse(BaseModel):
    """未払い明細がある注文を表す。

    Args:
        menu_order_id: 注文ID。
        token_symbol: 注文の通貨を示すトークンシンボル。
        items: 未払い数量が残る注文明細。

    Returns:
        注文単位にまとめた未払い明細。
    """

    menu_order_id: int
    token_symbol: str
    items: list[DeviceUnpaidItemResponse]


class DeviceUnpaidItemsResponse(BaseModel):
    """来店セッション内の未払い注文を返す。

    Args:
        orders: 未払い明細がある注文。該当なしの場合は空配列。

    Returns:
        取得時点で別会計の対象として選べる注文と明細。
    """

    orders: list[DeviceUnpaidOrderResponse]
