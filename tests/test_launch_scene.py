import launch_scene


def test_launch_scene_has_brand_and_no_prices():
    html = launch_scene.SCENE + launch_scene.CENTER
    assert "台股 BOT" in html.replace("&nbsp;", " ") or "BOT" in html
    assert "TAIWAN STOCK BOT" in html and "看懂籌碼" in html
    assert html.count("sbx-tk\"") >= 4          # 背景跑馬燈只放代號與名稱
    assert "%" not in launch_scene.SCENE.split("sbx-tks")[1].split("</div></div></div>")[0]
