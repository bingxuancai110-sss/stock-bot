"""Exercise real snapshot/connection functions without app startup or network."""
from datetime import date, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import Mock
import threading
import pytest
from test_radar_admission import install


def db_context(connections, idle=None):
    pool=Mock();pool.getconn.side_effect=connections
    ns=dict(connection_pool=pool,pool=SimpleNamespace(PoolError=type('PoolError',(Exception,),{})),
            time=SimpleNamespace(monotonic=lambda:100.0,sleep=Mock()),threading=threading,
            _DB_CONN_LOCK=threading.Lock(),_DB_CONN_CHECKOUT={},_DB_CONN_LAST_RETURN=idle or {},
            _DB_POOL_STARTED_AT=0,_DB_CONN_IDLE_PROBE_SECONDS=30,DB_DIAG_ENABLED=False,
            DB_POOL_FULL_WAIT_SECONDS=8.0)
    install(ns,'_discard_idle_db_connections');install(ns,'get_db_connection');return ns


def test_idle_ssl_socket_is_discarded_before_business_query():
    bad=Mock(closed=0);bad.cursor.return_value.execute.side_effect=RuntimeError('SSL bad record mac')
    good=Mock(closed=0);ns=db_context([bad,good],{id(good):99})
    assert ns['get_db_connection']() is good
    ns['connection_pool'].putconn.assert_called_once_with(bad,close=True)
    good.cursor.assert_not_called()
    assert id(bad) not in ns['_DB_CONN_LAST_RETURN']


def test_idle_healthy_probe_does_not_leak_a_transaction():
    conn=Mock(closed=0);ns=db_context([conn])
    assert ns['get_db_connection']() is conn
    conn.cursor.return_value.execute.assert_called_once_with('SELECT 1')
    conn.cursor.return_value.close.assert_called_once();conn.rollback.assert_called_once()


def test_hot_connection_has_no_probe_round_trip():
    conn=Mock(closed=0);ns=db_context([conn],{id(conn):99})
    assert ns['get_db_connection']() is conn;conn.cursor.assert_not_called()


def test_broken_pool_retries_are_bounded():
    conns=[Mock(closed=0) for _ in range(3)]
    for c in conns:c.cursor.return_value.execute.side_effect=RuntimeError('EOF')
    ns=db_context(conns)
    with pytest.raises(RuntimeError,match='無法取得'):ns['get_db_connection']()
    assert ns['connection_pool'].getconn.call_count==3
    assert ns['connection_pool'].putconn.call_count==3


def daily_context(official,mis=None):
    today=date(2026,11,16);state={'saved':set(),'rank':False};cursor=Mock();sql=['']
    cursor.execute.side_effect=lambda q,*a:sql.__setitem__(0,q)
    cursor.fetchone.side_effect=lambda:(1,) if 'leaderboard_members' in sql[0] else ((4,) if state['rank'] else (0,))
    conn=Mock();conn.cursor.return_value=cursor
    def save(uid,*args):state['saved'].add(uid);return True
    save=Mock(side_effect=save)
    def rank(**kwargs):state['rank']=True;return 4
    ns=dict(taiwan_today=lambda:today,_job_get_progress=lambda _:dict(stage='portfolio',index=0,total=2),
            get_all_position_user_ids=lambda:['A','B'],
            get_missing_portfolio_snapshot_user_ids=lambda _:[u for u in ['A','B'] if u not in state['saved']],
            get_db_connection=lambda:conn,release_db_connection=Mock(),is_twse_trading_day=lambda _:True,
            _taiwan_post_close=lambda:True,_run_taiex_reduction_alerts=lambda:'no alert fixture',
            _job_mark_progress=Mock(),fetch_taiex_summary=lambda:dict(close=30000,date='20261116',close_is_final=True),
            _market_date_matches=lambda value,day:value=='20261116',
            get_positions=lambda uid:[dict(code='2330' if uid=='A' else '2308',shares=2,cost=50)],merge_positions=lambda p:p,
            _load_stock_info_file_cache=Mock(),_market_cache={'map':{'2330':'上市','2308':'上市'}},
            _fetch_official_daily_close_quotes=Mock(return_value=official),_fetch_twse_mis_quotes=Mock(return_value=mis or {}),
            save_portfolio_snapshot=save,save_leaderboard_rank_snapshots=Mock(side_effect=rank),
            _load_persisted_leaderboard_page=lambda **k:dict(data_date=today,value=({k:[{}] for k in ['short','long','season','month']},None)) if state['rank'] else None,
            _leaderboard_date=lambda value:value,CLOSE_RECONNECT_SECONDS=(3,6,12),
            _official_close_reconnect_wait=Mock(return_value=None),time=Mock())
    install(ns,'_do_daily_snapshot');return ns,cursor


def quote(day='20261116'):
    return dict(close=100,close_date=day,close_is_final=True,source='TWSE MI_INDEX 官方正式收盤')


def test_official_closes_finish_core_without_mis_retry_tree():
    ns,cur=daily_context({'2330':quote(),'2308':quote()})
    assert '核心資料已完成' in ns['_do_daily_snapshot'](core_only_recovery=True)
    ns['_fetch_twse_mis_quotes'].assert_not_called()
    assert ns['save_portfolio_snapshot'].call_count==2
    ns['save_portfolio_snapshot'].assert_any_call('A',200,100,30000)
    ns['save_leaderboard_rank_snapshots'].assert_called_once_with(snapshot_date=date(2026,11,16))
    assert not any('DELETE FROM portfolio_snapshots' in c.args[0] for c in cur.execute.call_args_list)


def test_missing_close_uses_only_bounded_mis_and_never_publishes_partial_rank():
    ns,cur=daily_context({'2330':quote()},{'2308':quote('20261113')})
    assert '尚未完整' in ns['_do_daily_snapshot'](core_only_recovery=True)
    assert ns['save_portfolio_snapshot'].call_count==1
    ns['save_leaderboard_rank_snapshots'].assert_not_called()
    assert all(c.args[0]==['2308'] and c.kwargs['quick_mode'] for c in ns['_fetch_twse_mis_quotes'].call_args_list)
    assert not any('DELETE FROM portfolio_snapshots' in c.args[0] for c in cur.execute.call_args_list)


def test_official_failure_falls_back_to_valid_same_day_mis():
    mis={c:dict(quote(),source='TWSE MIS 官方正式收盤') for c in ['2330','2308']}
    ns,_=daily_context({},mis);ns['_fetch_official_daily_close_quotes'].side_effect=RuntimeError('temporary')
    assert '核心資料已完成' in ns['_do_daily_snapshot'](core_only_recovery=True)
    assert ns['save_portfolio_snapshot'].call_count==2


def test_dropped_exchange_connection_is_retried_inside_the_same_run():
    ns,_=daily_context({})
    ns['_fetch_official_daily_close_quotes'].side_effect=[{'2330':quote()},{},{'2308':quote()}]
    ns['_official_close_reconnect_wait'].return_value=3
    assert '核心資料已完成' in ns['_do_daily_snapshot'](core_only_recovery=True)
    ns['time'].sleep.assert_called_once()


def test_unpublished_close_does_not_wait_inside_the_job():
    ns,_=daily_context({'2330':quote()})
    assert '尚未完整' in ns['_do_daily_snapshot'](core_only_recovery=True)
    ns['time'].sleep.assert_not_called()


def recovery_context(boot_id,uptime):
    now=datetime(2026,12,24,14,4)
    cursor=Mock();cursor.fetchone.return_value=(True,now-timedelta(seconds=90),None,None,boot_id)
    conn=Mock();conn.cursor.return_value=cursor
    ns=dict(time=SimpleNamespace(monotonic=lambda:1000.0),_daily_snapshot_recovery_lock=threading.Lock(),
            _daily_snapshot_recovery_last_check=0.0,taiwan_now=lambda:now,is_twse_trading_day=lambda _:True,
            _BACKGROUND_JOB_SUBMISSION_LOCK=threading.RLock(),_BACKGROUND_JOB_QUEUED=set(),
            get_db_connection=lambda:conn,release_db_connection=Mock(),as_taiwan_datetime=lambda v:v,
            JOB_RECOVERY_MINUTES={'每日快照':5},run_in_background=Mock(),_do_daily_snapshot=Mock(),
            _JOB_BOOT_ID='mine',_JOB_BOOT_AT=1000.0-uptime,JOB_OWNER_OVERLAP_SECONDS=40)
    install(ns,'_job_owner_gone');install(ns,'_recover_interrupted_daily_snapshot');return ns


@pytest.mark.parametrize('boot_id,uptime,starts',[
    ('old',120,True),    # 上一個程序被部署中斷：馬上重跑，不等 5 分鐘
    ('old',30,False),    # 新舊程序還可能重疊
    ('mine',600,False),  # 自己正在跑
    (None,600,False)])   # 舊版留下、沒有記錄是誰
def test_job_cut_off_by_a_deploy_restarts_without_the_stale_wait(boot_id,uptime,starts):
    ns=recovery_context(boot_id,uptime);ns['_recover_interrupted_daily_snapshot']()
    assert ns['run_in_background'].called is starts


def test_scheduled_recovery_retries_until_core_is_verified():
    timer = Mock()
    recover = Mock(side_effect=[None, True])
    ns = dict(threading=SimpleNamespace(Lock=threading.Lock, Timer=timer),
              taiwan_now=lambda: datetime(2026, 11, 25, 14, 10),
              _daily_snapshot_recovery_lock=threading.Lock(),
              _daily_snapshot_retry_pending=False,
              _recover_interrupted_daily_snapshot=recover)
    install(ns, '_schedule_daily_snapshot_recovery')
    ns['_schedule_daily_snapshot_recovery']()
    ns['_schedule_daily_snapshot_recovery']()
    assert timer.call_count == 1
    timer.call_args.args[1]()
    assert timer.call_count == 2
    timer.call_args.args[1]()
    assert timer.call_count == 2
    assert recover.call_count == 2
    assert not ns['_daily_snapshot_retry_pending']


def test_radar_quote_overrides_reach_history_calculation_without_refetching_mis():
    from concurrent.futures import ThreadPoolExecutor
    price=Mock(side_effect=lambda code,*a,**k:{'code':code,'close':(k.get('official_quote') or {}).get('close',90)})
    ns=dict(ThreadPoolExecutor=ThreadPoolExecutor,_market_cache={'map':{'2330':'上市','2308':'上市'}},
            _suffix_cache={},_load_stock_info_file_cache=Mock(),get_realtime_stock=price,
            _fetch_twse_mis_quotes=Mock(side_effect=AssertionError('duplicate MIS request')),
            _DAILY_SNAPSHOT_DOWNLOAD_CONTEXT=SimpleNamespace())
    install(ns,'get_realtime_stocks_bulk')
    value=ns['get_realtime_stocks_bulk'](['2330','2308'],workers=2,skip_mis=True,quote_overrides={'2330':{'close':100}})
    assert value['2330']['close']==100 and value['2308']['close']==90
    ns['_fetch_twse_mis_quotes'].assert_not_called()
    assert all(c.kwargs['include_mis'] is False for c in price.call_args_list)


def test_full_pool_waits_for_a_free_connection_instead_of_failing():
    conn=Mock(closed=0);ns=db_context([])
    full=ns['pool'].PoolError('connection pool exhausted')
    clock=iter([100.0+i*0.1 for i in range(200)])
    ns['time']=SimpleNamespace(monotonic=lambda:next(clock),sleep=Mock())
    ns['connection_pool'].getconn.side_effect=[full]*5+[conn]
    ns['_DB_CONN_LAST_RETURN'][id(conn)]=200.0
    assert ns['get_db_connection']() is conn
    assert ns['connection_pool'].getconn.call_count==6


def test_full_pool_gives_up_after_the_wait_limit():
    ns=db_context([])
    full=ns['pool'].PoolError('connection pool exhausted')
    clock=iter([100.0+i for i in range(200)])
    ns['time']=SimpleNamespace(monotonic=lambda:next(clock),sleep=Mock())
    ns['connection_pool'].getconn.side_effect=[full]*50
    with pytest.raises(type(full)):ns['get_db_connection']()
    assert ns['connection_pool'].getconn.call_count<12
