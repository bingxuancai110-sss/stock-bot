from pathlib import Path
from playwright.sync_api import sync_playwright
from urllib.parse import urlparse
import os
root=Path(os.environ.get('STOCKBOT_UI_ARTIFACTS','/tmp/stockbot-ui-validation'))
with sync_playwright() as p:
 b=p.chromium.launch(channel='chrome',args=['--disable-gpu','--disable-background-networking'])
 page=b.new_page(viewport={'width':390,'height':844},is_mobile=True,has_touch=True)
 page.add_init_script("""{
   const fetchPage = window.fetch.bind(window);
   window.delayedPages = [];
   window.fetch = (url, options) => {
     if (new URL(url.url || url, location.href).pathname !== '/web/active-etf') return fetchPage(url, options);
     // Deliver even cancelled responses to exercise the router's sequence check.
     return new Promise(resolve => delayedPages.push(() => resolve(new Response(
       '<section class="active-etf test" style="height:2200px">Test</section>',
       {headers:{'Content-Type':'text/html'}}))));
   };
 }""")
 errors=[]
 page.on('pageerror',lambda e:errors.append(str(e)))
 def route(r):
  u=urlparse(r.request.url).path
  if u.startswith('/static/') and Path(u[1:]).is_file():r.fulfill(path=u[1:])
  elif r.request.resource_type=='document':r.fulfill(path=root/'workbench.html')
  elif '/api/' in u:r.fulfill(json={'ok':True,'rows':[],'meta':{},'updates':[]})
  else:r.fulfill(body='<div style="height:2200px">fixture</div>',content_type='text/html')
 page.route('**/*',route)
 page.set_default_timeout(10000)
 page.goto('https://fixture.test/web/workbench')
 page.wait_for_timeout(500)
 main='[data-etf-nav-group=main]'
 etf='[data-etf-nav-group=etf]'
 def check(sel):
  assert page.locator(sel).is_visible() and page.locator('[data-etf-nav-group]:visible').count()==1,(page.url,errors)
  assert page.locator('[data-etf-nav-group][inert][hidden]').count()==1
 def enter():
  page.locator(main+' [data-app-nav-key=active_etf]').dispatch_event('click')
  page.wait_for_timeout(160)
 def respond():
  page.evaluate('delayedPages.splice(0).forEach(send => send())')
  page.wait_for_timeout(350)
 check(main)
 enter()
 assert page.evaluate('delayedPages.length'), 'Expected a pending ETF request'
 check(main)
 page.locator(main+' .on').dispatch_event('click')
 respond()
 check(main)
 enter()
 check(main)
 respond()
 check(etf)
 for w in (375,390,430):
  page.set_viewport_size(dict(width=w,height=840))
  page.evaluate('window.scrollTo(0,500)')
  page.wait_for_timeout(100)
  check(etf)
  assert page.locator(etf+' a').count() in (5,6)
 page.locator(etf+' [data-app-nav-key=etf_lookup]').dispatch_event('click')
 respond()
 check(etf)
 assert page.locator(etf+' .on').get_attribute('data-app-nav-key')=='etf_lookup'
 page.go_back(); page.wait_for_timeout(900)
 respond()
 check(etf)
 page.go_back(); page.wait_for_timeout(900)
 respond()
 check(main)
 page.emulate_media(reduced_motion='reduce')
 enter()
 respond()
 check(etf)
 page.locator(etf+' [data-etf-exit]').dispatch_event('click')
 page.wait_for_timeout(650)
 check(main)
 assert not errors,errors
 print('PASS')
 page.unroute_all(behavior="ignoreErrors")
 b.close()
