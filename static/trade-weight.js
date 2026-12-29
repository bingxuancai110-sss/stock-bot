/* 買賣表單上的「這檔占比」：買前／賣前 → 之後。
 * 分母和持股頁一樣是持股市值＋現金。有記現金時，和送出後的回算一致（cash_ledger.py）：
 * 買進（有勾「從現金扣」）扣現金、不夠扣到 0，賣出加回現金；沒記現金就只算股票。現價用卡片上的市值回推，新股票沒有現價就用填的成本價。 */
(function(){
  'use strict';
  if(window.StockBotTradeWeight)return;
  const num=v=>{const n=Number(String(v||'').replace(/,/g,''));return Number.isFinite(n)&&n>0?n:0};
  const field=(form,name)=>num(form.querySelector('[name="'+name+'"]')?.value);
  const pct=n=>n.toFixed(1)+'%';

  function read(form){
    const app=form.closest('#portfolio-v2')||document.getElementById('portfolio-v2');
    const alloc=app&&app.querySelector('.position-allocation');
    if(!alloc||alloc.dataset.allocationReady!=='true'||alloc.dataset.allocationCash==='')return null;
    const isBuy=form.matches('form.add');
    const code=isBuy?String(form.querySelector('[name="code"]')?.value||'').trim().toUpperCase()
      :form.closest('.position-card')?.dataset.positionCode;
    if(!code)return null;
    const cash=Number(alloc.dataset.allocationCash)||0;
    let stocks=0,value=0,held=0;
    for(const card of app.querySelectorAll('.position-card[data-position-code]')){
      const v=Number(card.dataset.sortValue)||0;
      if(!v)return null;               // 有一檔沒行情，分母就不準
      stocks+=v;
      if(card.dataset.positionCode===code){value=v;held=Number(card.dataset.shares)||0;}
    }
    const tracked=cash>0||!!alloc.dataset.cashTracked;
    const fromCash=!!form.querySelector('[name="from_cash"]')?.checked;
    const now=stocks+cash?value/(stocks+cash)*100:0;
    const qty=field(form,isBuy?'shares':'sell_shares');
    const price=held?value/held:0;
    let nextValue,nextCash;
    if(isBuy){
      const cost=field(form,'cost');
      if(!qty||!(price||cost))return held?{now,next:null,isBuy,cash}:null;
      const paid=qty*(cost||price)+field(form,'buy_fee');
      nextValue=value+qty*(price||cost);
      nextCash=tracked&&fromCash?Math.max(0,cash-paid):cash;
    }else{
      if(!held)return null;
      if(!qty||qty>held)return {now,next:null,isBuy,cash};
      nextValue=value-qty*price;
      const got=qty*(field(form,'sell_price')||price)-field(form,'fee')-field(form,'tax');
      nextCash=tracked?Math.max(0,cash+got):0;
    }
    const total=stocks-value+nextValue+nextCash;
    return {now,next:total?nextValue/total*100:0,isBuy,moves:tracked&&(isBuy?fromCash&&cash>0:true)};
  }

  function text(form){
    const r=read(form);
    if(!r)return '';
    return r.next==null?pct(r.now):pct(r.now)+' → '+pct(r.next);
  }

  function paint(form){
    // 現金是在頁面上才剛填的，勾選框也要跟著出現
    const box=form.querySelector('[data-from-cash]');
    const alloc=form.closest('#portfolio-v2')?.querySelector('.position-allocation');
    if(box&&alloc)box.hidden=!(Number(alloc.dataset.allocationCash)>0);
    const row=form.querySelector('[data-trade-weight]');
    if(!row)return;
    const r=read(form);
    row.hidden=!r;
    if(!r)return;
    const word=text(form),out=row.querySelector('b'),note=row.querySelector('small');
    out.dataset.homeOriginal=word;
    out.textContent=window.__stockbotHomePrivacyMasked===true?'******':word;
    note.textContent=r.next==null||!r.moves?'':r.isBuy?'買進的錢從現金扣':'賣出的錢加回現金';
  }

  const forms='#portfolio-v2 form.add, #portfolio-v2 form.sellpanel';
  const repaint=e=>{const form=e.target.closest?.(forms);if(form)paint(form);};
  ['input','change','focusin'].forEach(type=>document.addEventListener(type,repaint));
  // 展開賣出面板時（股數可能已經預帶好）也要算
  document.addEventListener('toggle',e=>{
    if(!e.target.matches?.('#portfolio-v2 details')||!e.target.open)return;
    e.target.querySelectorAll('form.sellpanel').forEach(paint);
  },true);
  // 從卡片按「買進」時代號是程式填的，不會有 input 事件
  document.addEventListener('click',e=>{
    if(!e.target.closest?.('#portfolio-v2'))return;
    setTimeout(()=>document.querySelectorAll('#portfolio-v2 dialog[open] form.add').forEach(paint),0);
  });
  window.StockBotTradeWeight={text};
})();
