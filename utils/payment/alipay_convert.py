"""Legacy payment conversion compatibility API.

Payment remains in the official mobile app. No private keys, payment payloads,
or network-based conversion are included in this repository.
"""
import logging


logger = logging.getLogger(__name__)


class AiliPay:
    """Keep existing callers compatible without bundled payment credentials."""

    def convert_alipay_to_h5(self, alipay_sdk):
        """Return no converted URL; never transmit or log the payment payload."""
        logger.warning("[支付提示] 自动支付链接转换已停用，请打开手机 CPP App，在待支付订单中付款")
        return None
