"""LINE 安裝教學圖片的網址。圖檔在 data/install_images/，舊網址都保留給已發出的 LINE 訊息用。"""
from pathlib import Path

from flask import make_response

FOLDER = Path(__file__).with_name("data") / "install_images"
NO_STORE = "no-store, max-age=0, must-revalidate"
FOREVER = "public, max-age=31536000, immutable"

# (網址檔名, endpoint, 圖檔, 快取方式)；網址副檔名和圖檔格式不一定相同，類型以圖檔為準。
IMAGES = (
    ("share.jpg", "line_install_share_image", "tutorial-share.jpg", FOREVER),
    ("menu.jpg", "line_install_menu_image", "tutorial-menu.jpg", FOREVER),
    ("add-home.jpg", "line_install_addhome_image", "tutorial-addhome.jpg", FOREVER),
    ("onepage.jpg", "line_install_onepage_image", "tutorial-onepage.jpg", FOREVER),
    ("user-share-v121.png", "line_install_user_share_v121_image", "user-share-v120.jpg", NO_STORE),
    ("user-iphone-addhome-v121.png", "line_install_user_iphone_addhome_v121_image", "user-iphone-addhome-v120.png", NO_STORE),
    ("user-android-menu-v121.png", "line_install_user_android_menu_v121_image", "user-android-menu-v120.png", NO_STORE),
    ("user-android-addhome-v121.png", "line_install_user_android_addhome_v121_image", "user-android-addhome-v120.png", NO_STORE),
    ("user-share-v120.png", "line_install_user_share_v120_image", "user-share-v120.jpg", NO_STORE),
    ("user-iphone-addhome-v120.png", "line_install_user_iphone_addhome_v120_image", "user-iphone-addhome-v120.png", NO_STORE),
    ("user-android-menu-v120.png", "line_install_user_android_menu_v120_image", "user-android-menu-v120.png", NO_STORE),
    ("user-android-addhome-v120.png", "line_install_user_android_addhome_v120_image", "user-android-addhome-v120.png", NO_STORE),
    ("hero-v119.jpg", "line_install_hero_v119_image", "tutorial-hero-v119.png", FOREVER),
    ("android-menu.jpg", "line_install_android_menu_image", "tutorial-android-menu.jpg", FOREVER),
    ("android-addhome.jpg", "line_install_android_addhome_image", "tutorial-android-addhome.jpg", FOREVER),
    ("compact-v110.jpg", "line_install_compact_v110_image", "tutorial-compact-v110.jpg", FOREVER),
    ("tutorial.jpg", "line_install_tutorial_image", "tutorial-onepage.jpg", FOREVER),
)


def _view(filename, cache_control):
    mimetype = "image/png" if filename.endswith(".png") else "image/jpeg"

    def view():
        response = make_response((FOLDER / filename).read_bytes())
        response.headers["Content-Type"] = mimetype
        response.headers["Cache-Control"] = cache_control
        return response
    return view


def register(app):
    for url_name, endpoint, filename, cache_control in IMAGES:
        app.add_url_rule("/line-assets/install/" + url_name, endpoint, _view(filename, cache_control))
