from pathlib import Path


def test_loading_shell_replaces_every_placeholder_it_uses():
    """載入殼的 HTML 是普通字串，佔位符要靠 .replace 帶入；漏掉就會把 {…} 原樣顯示在手機上。"""
    src = (Path(__file__).resolve().parents[1] / "main.py").read_text(encoding="utf-8")
    start = src.index("def render_loading_shell")
    end = src.index("def wants_fragment", start)
    body = src[start:end]
    for name in ("loader_title", "loader_status", "loader_foot", "launch_scene_html"):
        if "{" + name + "}" in body:
            assert '.replace("{' + name + '}"' in body, name


def test_inst_rows_regex_not_swallowed_by_fstring():
    """f-string 裡的 {3} 會被當成運算式變成 3，法人榜會永遠空白。"""
    from pathlib import Path
    src = Path(__file__).resolve().parents[1].joinpath("main.py").read_text(encoding="utf-8")
    start = src.index("def _inst_rows(")
    body = src[start:start + 1500]
    assert "[0-9]{{3}}" in body and "[0-9]{3}$" not in body


def test_warrant_codes_are_not_collected():
    from pathlib import Path
    src = Path(__file__).resolve().parents[1].joinpath("main.py").read_text(encoding="utf-8")
    start = src.index("def _is_warrant_code(")
    ns = {}
    exec(src[start:src.index("def save_t86_history")], ns)
    f = ns["_is_warrant_code"]
    assert f("030001") and f("089999") and f("912000")
    assert not f("006201") and not f("00400A") and not f("2330") and not f("00878")
    assert src.count("_is_warrant_code(") >= 4  # 上市、上櫃解析與寫入各擋一次
