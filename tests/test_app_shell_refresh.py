"""部署後 App 一直開著也要換上新樣式：換頁發現外框版本不同就整頁載入。"""
import main


def test_web_responses_carry_shell_version():
    response = main.app.test_client().get("/web/offline")
    assert main.APP_SHELL_VERSION
    assert response.headers["X-StockBot-Shell"] == main.APP_SHELL_VERSION


def test_shell_version_follows_deployed_commit(monkeypatch):
    monkeypatch.setenv("RENDER_GIT_COMMIT", "abcdef1234567890")
    assert main._app_shell_version() == "abcdef123456"
    monkeypatch.delenv("RENDER_GIT_COMMIT")
    assert len(main._app_shell_version()) == 12
