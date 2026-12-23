import push_layout as pl
import stock_alerts
import swing_list


def test_lines_break_only_between_facts():
    assert pl.lines("每股配 4.95 元", "約領 990 元") == "每股配 4.95 元，約領 990 元"
    assert pl.lines("最多 6,000 張", "", "222.6 到 416.9 元之間買回") == "最多 6,000 張\n222.6 到 416.9 元之間買回"


def test_title_names_the_stocks_and_stays_on_one_line():
    assert pl.who(["聯發科", "旺矽"], "跌破支撐") == "聯發科、旺矽 跌破支撐"
    many = pl.who(["資拓宏宇", "聯發科", "旺矽", "創意"], "跌破關鍵價")
    assert "4 檔" in many and pl.width(many) <= pl.TITLE
    assert pl.rows(["一", "二", "三", "四", "五"], "檔") == "一\n二\n三\n還有 2 檔"


def test_mixed_alerts_say_which_line_each_stock_broke():
    def hit(text, line, price, gain, after):
        return {"side": "down", "reasons": [(text, line)], "price": price, "gain": gain, "next": after}
    [(title, body, codes)] = stock_alerts.build(
        {"2383": hit("跌破支撐", 3265, 3230, 5, 2560), "3443": hit("跌破月線", 6240, 6165, -8, 4858)}, {"3443": "創意", "2383": "台光電"})
    assert title == "創意、台光電 跌破關鍵價" and codes == ["3443", "2383"]
    assert body == "創意 破月線，賠 8%，守 4,858\n台光電 破支撐，賺 5%，守 2,560"
    assert all(pl.width(row) <= pl.LINE for row in body.split("\n"))


def test_single_swing_signal():
    news = [{"title": "買進 麗臺 2465", "detail": "收盤 98.50，先買七成。跌破 83.73 停損。", "event_key": "buy:2465"}]
    assert swing_list.push_text(news) == ("波段 買進 麗臺", "收盤 98.50，先買七成\n跌破 83.73 停損")
