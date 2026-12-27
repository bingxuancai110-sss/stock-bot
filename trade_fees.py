"""手續費、交易稅、個人投資設定，以及 ETF 判斷。"""
from db_core import get_db_connection, release_db_connection



def get_profile(user_id):
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT age_band, horizon, asset_share, income_type,
                   drawdown_experience, loss_alert_pct, position_alert_pct,
                   check_frequency, holding_period, other_assets,
                   fee_discount, min_fee
            FROM user_profile WHERE user_id = %s
        """, (str(user_id).strip(),))
        r = cursor.fetchone()
        cursor.close()
        if not r:
            return {}
        keys = ["age_band", "horizon", "asset_share", "income_type",
                "drawdown_experience", "loss_alert_pct", "position_alert_pct",
                "check_frequency", "holding_period", "other_assets",
                "fee_discount", "min_fee"]
        return dict(zip(keys, r))
    except Exception as e:
        print(f"❌ 讀取設定失敗: {e}")
        return {}
    finally:
        release_db_connection(conn)

# ── 交易成本 ──
# 台股：手續費 0.1425%（買賣各一次，券商多有折扣，且通常有最低收費），
# 證交稅賣出時收，一般股票 0.3%、ETF 0.1%。
BROKER_FEE_RATE = 0.001425

TAX_RATE_STOCK = 0.003

TAX_RATE_ETF = 0.001

DEFAULT_FEE_DISCOUNT = 1.0   # 1.0 = 無折扣

DEFAULT_MIN_FEE = 20


def is_etf(code):
    """台股 ETF 代號以 00 開頭；主動式 ETF 如 00981A 也屬之。"""
    return str(code).startswith("00")


def broker_fee(amount, discount=DEFAULT_FEE_DISCOUNT, min_fee=DEFAULT_MIN_FEE):
    """單筆手續費。小額交易會被最低收費拉高，這對零股影響很大。"""
    if amount <= 0:
        return 0.0
    return max(min_fee, amount * BROKER_FEE_RATE * discount)


def get_fee_settings(profile):
    return (profile.get("fee_discount") or DEFAULT_FEE_DISCOUNT,
            profile.get("min_fee") if profile.get("min_fee") is not None
            else DEFAULT_MIN_FEE)
