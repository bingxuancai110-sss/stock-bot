import ast
from functools import wraps
import html
from pathlib import Path
import re
from unittest.mock import MagicMock, Mock
from urllib.parse import quote

from flask import Flask, request, abort, make_response
import pytest

from settings_theme import ThemeStore, create_blueprint
from main_function_loader import source as main_source

SOURCE = main_source()
THEMES = ast.literal_eval(re.search(r'(?ms)^WEB_UI_THEMES = (\{.*?^\})', SOURCE)[1])


def actual_settings(uid='fixture-user', theme='mist'):
    ns = dict(request=request, html=html, quote=quote, make_response=make_response,
        WEB_UI_THEMES=THEMES, get_web_ui_theme=lambda uid:theme,
        is_admin=lambda uid:False, valid_web_csrf=lambda:True,
        save_web_ui_theme=lambda uid,value:True,
        csrf_hidden_input=lambda:'<input type="hidden" name="csrf_token" value="fixture-csrf">',
        inject_csrf_inputs=lambda body:body, preserve_web_token=lambda body:body,
        _settings_line_row_html=lambda uid:'', _web_unlink_line=lambda uid:'', PUSH_SETTINGS_CARD_HTML='',
        render_page=lambda title,body,nav_active:'<header class="app-header"><h1>'+title+'</h1></header><main id="app-page-content">'+body+'</main>')
    for name in ('wants_fragment','respond_page','web_settings'):
        match=re.search(r'(?ms)^def '+name+r'\b.*?(?=^(?:def |class |@app\.|@web_login_required)|\Z)',SOURCE)
        node=ast.parse(match[0]).body[0];node.decorator_list=[]
        exec(compile(ast.Module(body=[node],type_ignores=[]),name,'exec'),ns)
    return ns['web_settings'](uid)


def test_real_settings_fragment_never_includes_a_second_page_header():
    app=Flask(__name__)
    with app.test_request_context('/web/settings?s=appearance&fragment=1'):
        response=actual_settings()
        body=response.get_data(as_text=True)
        assert 'data-settings-theme-form' in body
        assert '<html' not in body and 'class="app-header"' not in body
        assert response.headers['Cache-Control'].startswith('no-store')
    with app.test_request_context('/web/settings'):
        assert actual_settings().count('class="app-header"') == 1


def test_legacy_global_submit_guard_excludes_only_managed_theme_form():
    assert 'form[data-settings-theme-form]' in SOURCE
    assert 'form.add, form.sellpanel, form[data-form-purpose="leaderboard-settlement"], form[data-settings-theme-form]' in SOURCE


def client(store=None):
    store = store or Mock()
    def login(fn):
        @wraps(fn)
        def wrapper():
            uid=request.headers.get('X-Fixture-User')
            if not uid:abort(401)
            return fn(uid)
        return wrapper
    app=Flask(__name__)
    app.register_blueprint(create_blueprint(web_login_required=login,
        valid_csrf=lambda uid:request.form.get('csrf_token') == 'csrf-'+uid,
        store_factory=lambda:store,themes=THEMES))
    return app.test_client(),store


def test_authenticated_user_binding_and_persisted_acknowledgment():
    http,store=client();store.save.return_value='paper';store.read.return_value='paper'
    response=http.post('/web/api/settings/theme',headers={'X-Fixture-User':'owner'},
        data={'ui_theme':'paper','csrf_token':'csrf-owner','user_id':'other'})
    assert response.status_code == 200 and response.json['theme'] == 'paper'
    store.save.assert_called_once_with('owner','paper')
    assert response.json['state'] == 'saved' and response.headers['Cache-Control'] == 'no-store'
    assert http.get('/web/api/settings/theme',headers={'X-Fixture-User':'owner'}).json['theme'] == 'paper'
    store.read.assert_called_once_with('owner')


def test_login_csrf_and_invalid_theme_are_rejected_without_writes():
    http,store=client()
    assert http.post('/web/api/settings/theme',data={'ui_theme':'paper'}).status_code == 401
    assert http.post('/web/api/settings/theme',headers={'X-Fixture-User':'owner'},data={'ui_theme':'paper','csrf_token':'csrf-other'}).status_code == 403
    assert http.post('/web/api/settings/theme',headers={'X-Fixture-User':'owner'},data={'ui_theme':'bad','csrf_token':'csrf-owner'}).status_code == 400
    store.save.assert_not_called()


def test_database_failure_is_unknown_instead_of_false_success_or_mist_default():
    http,store=client();store.save.side_effect=RuntimeError('connection lost');store.read.side_effect=RuntimeError('unavailable')
    response=http.post('/web/api/settings/theme',headers={'X-Fixture-User':'owner'},data={'ui_theme':'paper','csrf_token':'csrf-owner'})
    assert response.status_code == 503 and response.json['state'] == 'unknown'
    response=http.get('/web/api/settings/theme',headers={'X-Fixture-User':'owner'})
    assert response.status_code == 503 and 'theme' not in response.json


def test_store_changes_only_theme_for_requested_user_and_commits_before_return():
    conn=MagicMock();cur=conn.cursor.return_value.__enter__.return_value
    cur.fetchone.return_value=('neon',);release=Mock()
    assert ThemeStore(lambda:conn,release,THEMES).save('owner','neon') == 'neon'
    sql,params=cur.execute.call_args.args
    assert params == ('owner','neon') and 'RETURNING ui_theme' in sql
    assert 'positions' not in sql and 'ui_theme=EXCLUDED.ui_theme' in sql
    conn.commit.assert_called_once();release.assert_called_once_with(conn)


def test_commit_failure_or_missing_returning_row_never_acknowledged():
    conn=MagicMock();cur=conn.cursor.return_value.__enter__.return_value
    cur.fetchone.return_value=('paper',);conn.commit.side_effect=RuntimeError('lost commit response')
    with pytest.raises(RuntimeError):ThemeStore(lambda:conn,lambda c:None,THEMES).save('owner','paper')
    conn.rollback.assert_called_once()
    conn=MagicMock();conn.cursor.return_value.__enter__.return_value.fetchone.return_value=None
    with pytest.raises(ValueError):ThemeStore(lambda:conn,lambda c:None,THEMES).save('owner','mist')
    conn.commit.assert_not_called()


def test_effective_default_only_when_database_read_succeeds_without_profile():
    conn=MagicMock();conn.cursor.return_value.__enter__.return_value.fetchone.return_value=None
    assert ThemeStore(lambda:conn,lambda c:None,THEMES).read('owner') == 'mist'


def test_all_styles_have_preview_data_and_their_own_css():
    css = Path('static/theme-styles.css').read_text(encoding='utf-8')
    assert set(THEMES) == {'mist', 'night', 'paper', 'vivid', 'glass', 'neon', 'pop'}
    for key, theme in THEMES.items():
        assert theme['label'] and theme['description']
        for color_key in ('page', 'surface', 'soft', 'ink', 'muted', 'line', 'brand', 'hero'):
            assert re.fullmatch(r'#[0-9A-Fa-f]{6}', theme[color_key])
        assert theme['font'] in {'sans', 'serif', 'mono'} and isinstance(theme['radius'], int)
        assert f':root[data-ui-theme="{key}"]' in css
    # 樣式層要在所有頁面樣式之前宣告，!important 才壓得過各頁 layer。
    assert SOURCE.index('<style>@layer todaytop,sbstyle;</style>') < SOURCE.index('<style>{BASE_CSS}</style>')
    assert '/static/theme-styles.css' in SOURCE
    assert 'repeat(auto-fit,minmax(180px,1fr))' in SOURCE


def test_old_palette_names_read_as_nearest_new_style():
    aliases = ast.literal_eval(re.search(r'(?ms)^WEB_UI_THEME_ALIASES = (\{.*?^\})', SOURCE)[1])
    assert set(aliases.values()) <= set(THEMES)
    for old in ('warm', 'stone', 'forest', 'sand', 'ocean', 'plum', 'coral', 'mint'):
        conn=MagicMock();conn.cursor.return_value.__enter__.return_value.fetchone.return_value=(old,)
        assert ThemeStore(lambda:conn,lambda c:None,THEMES,aliases).read('owner') == aliases[old]


def test_frontend_accepts_every_server_theme_key():
    source = (Path('static/settings-theme.js')).read_text(encoding='utf-8')
    match = re.search(r"var valid = \[(.*?)\];", source)
    assert match
    client_themes = set(re.findall(r"'([a-z]+)'", match.group(1)))
    assert client_themes == set(THEMES)
