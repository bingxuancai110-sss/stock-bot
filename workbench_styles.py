"""選股台的樣式和網頁腳本。"""


WORKBENCH_V2_CSS = """<style id="wbx-css">
#wb-rows .wbx-panel{--wbx-up:var(--st-up,#E0383B);--wbx-down:var(--st-down,#0F9D63);--wbx-ink:var(--st-ink,var(--ink,#13283B));--wbx-soft:var(--st-ink-soft,var(--ink-soft,#4D6074));--wbx-faint:var(--st-ink-faint,#8495A6);--wbx-line:var(--st-line,var(--rule,#E1E7ED));--wbx-card:var(--st-surface,#fff);--wbx-tint:var(--st-soft,#EEF2F5);--wbx-accent:var(--st-accent,#1F5A85);display:block;color:var(--wbx-ink)}
#wb-rows .wbx-hd{padding:2px 2px 10px}
#wb-rows .wbx-hd h3{margin:0 0 3px;font-size:20px;font-weight:700;color:var(--wbx-ink)}
#wb-rows .wbx-hd p{margin:0;font-size:12.5px;line-height:1.6;color:var(--wbx-soft)}
#wb-rows .wbx-hd b{color:var(--wbx-ink);font-variant-numeric:tabular-nums}
#wb-rows .wbx-warn{color:#B25E00;background:rgba(255,166,0,.14);border-radius:999px;padding:1px 8px;font-size:11.5px}
#wb-rows .wbx-tabs{display:flex;gap:20px;border-bottom:1px solid var(--wbx-line);margin:0 0 6px}
#wb-rows .wbx-tab{appearance:none;margin:0!important;min-height:0!important;height:auto!important;border:0!important;border-radius:0!important;background:transparent!important;box-shadow:none!important;padding:8px 0 9px!important;font:inherit;font-size:14px;color:var(--wbx-soft)!important;position:relative;cursor:pointer;white-space:nowrap}
#wb-rows .wbx-tab b{font-size:12px;margin-left:4px;color:var(--wbx-faint);font-weight:600}
html body #wb-rows .wbx-tabs .wbx-tab.wbx-cur{color:var(--wbx-ink)!important;font-weight:700;background:transparent!important;box-shadow:none!important;border-radius:0!important;padding:8px 0 9px!important}
#wb-rows .wbx-tab.wbx-cur:after{content:"";position:absolute;left:0;right:0;bottom:-1px;height:3px;border-radius:3px;background:var(--wbx-accent)}
#wb-rows .wbx-views{gap:18px;margin:0 0 12px;overflow-x:auto;scrollbar-width:none}
#wb-rows .wbx-views .wbx-tab{flex:none;min-height:44px!important}
#wb-rows .wbx-boards .hc-ztabs,#wb-rows .wbx-boards .hc-z{display:none}
#wb-rows .wbx-boards[data-view="1"] .hc-z-1,#wb-rows .wbx-boards[data-view="2"] .hc-z-2,#wb-rows .wbx-boards[data-view="3"] .hc-z-3{display:block!important}
#wb-rows .wbx-help{margin:4px 2px 6px;font-size:12px;line-height:1.55;color:var(--wbx-faint)}
#wb-rows .wbx-sec{display:flex;align-items:center;gap:8px;font-size:12px;color:var(--wbx-soft);margin:14px 2px 6px}
#wb-rows .wbx-sec:after{content:"";flex:1;height:1px;background:var(--wbx-line)}
#wb-rows .wbx-sec b{font-size:13px}
#wb-rows .wbx-list{background:var(--wbx-card);border-radius:16px;box-shadow:var(--st-shadow,0 1px 2px rgba(16,40,64,.04),0 6px 18px rgba(16,40,64,.05));overflow:hidden;margin-top:0}
#wb-rows .wbx-card{appearance:none;margin:0!important;min-height:0!important;height:auto!important;width:100%;text-align:left;border:0!important;border-top:1px solid var(--wbx-tint)!important;border-radius:0!important;background:transparent!important;box-shadow:none!important;font:inherit;color:var(--wbx-ink)!important;cursor:pointer;padding:11px 12px!important}
#wb-rows .wbx-list>.wbx-card:first-child{border-top:0!important}
#wb-rows .wbx-card:active{background:var(--wbx-tint)!important}
html body#stockbot-app #stockbot-shell #app-page-content #wb-rows .wbx-card:is(.ui-pressed,:active,:hover){background:var(--wbx-tint)!important;box-shadow:none!important;color:var(--wbx-ink)!important;-webkit-text-fill-color:currentColor!important}
#wb-rows .wbx-cau{display:flex;align-items:center;gap:5px;margin-top:7px;font-size:12px!important;font-weight:600!important}
#wb-rows .wbx-cau svg{width:13px;height:13px;flex:none;fill:none;stroke:currentColor;stroke-width:2.2;stroke-linecap:round;stroke-linejoin:round}
#wb-rows .wbx-rules{margin:14px 0 0;padding:16px 16px 2px;border-radius:18px;background:var(--wbx-card)}
#wb-rows .wbx-rules h4{margin:0 0 14px;font-size:15px;font-weight:700;color:var(--wbx-ink)}
#wb-rows .wbx-step{position:relative;display:grid;grid-template-columns:34px minmax(0,1fr);gap:12px;padding:0 0 18px}
#wb-rows .wbx-step>i{display:grid;place-items:center;width:34px;height:34px;border-radius:50%;background:var(--st-accent,#1F5C87);color:var(--st-on-accent,#fff);-webkit-text-fill-color:currentColor;font-style:normal;font-size:15px;font-weight:800}
#wb-rows .wbx-step:not(:last-child)::before{content:"";position:absolute;left:16px;top:38px;bottom:4px;width:2px;border-radius:1px;background:var(--wbx-line)}
#wb-rows .wbx-step>div>b{display:block;padding-top:6px;font-size:15px;font-weight:700;color:var(--wbx-ink)}
#wb-rows .wbx-step p{margin:4px 0 0;font-size:13px;line-height:1.65;color:var(--wbx-soft)}
#wb-rows .wbx-fac{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:6px;margin-top:10px}
#wb-rows .wbx-fac>div{padding:9px 10px;border-radius:12px;background:var(--wbx-tint)}
#wb-rows .wbx-fac b{display:block;font-size:13.5px;font-weight:700;color:var(--wbx-ink)}
#wb-rows .wbx-fac small{display:block;margin-top:3px;font-size:12px;line-height:1.5;color:var(--wbx-soft)}
#wb-rows .wbx-chips{display:flex;flex-wrap:wrap;gap:6px;margin-top:10px}
#wb-rows .wbx-chips span{padding:5px 10px;border-radius:9px;background:var(--wbx-tint);font-size:12.5px;font-weight:600;color:var(--wbx-soft)}
#wb-rows .wbx-row{display:grid!important;grid-template-columns:34px minmax(0,1fr) 84px 62px;gap:8px;align-items:center}
#wb-rows .wbx-invalid{opacity:.8}
#wb-rows .wbx-ring{width:30px;height:30px;border-radius:50%;display:grid;place-items:center;background:conic-gradient(var(--wbx-accent) calc(var(--p,0)*1%),var(--wbx-line) 0)}
#wb-rows .wbx-ring i{width:22px;height:22px;border-radius:50%;background:var(--wbx-card);display:grid;place-items:center;font-style:normal;font-size:12px;font-weight:700;color:var(--wbx-ink)}
#wb-rows .wbx-ring-off{background:var(--wbx-line)}
#wb-rows .wbx-ring-off i{font-size:9.5px;font-weight:600;color:var(--wbx-faint)}
#wb-rows .wbx-main{display:flex;flex-direction:column;gap:2px;min-width:0}
#wb-rows .wbx-nm{display:flex;align-items:baseline;gap:5px;min-width:0}
#wb-rows .wbx-nm b{font-size:15px;font-weight:700;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
#wb-rows .wbx-nm small{font-size:11px;color:var(--wbx-faint);font-variant-numeric:tabular-nums}
#wb-rows .wbx-tg{font-size:11px;line-height:1.4;color:var(--wbx-faint);overflow:hidden;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical}
#wb-rows .wbx-flowb{display:flex;flex-direction:column;gap:4px;min-width:0}
#wb-rows .wbx-flowb em{font-style:normal;font-size:12px;font-weight:700;font-variant-numeric:tabular-nums;text-align:right}
#wb-rows .wbx-bar,#wb-rows .wbx-cbar{display:block;height:6px;border-radius:3px;background:var(--wbx-tint);overflow:hidden}
#wb-rows .wbx-bar i,#wb-rows .wbx-cbar i{display:block;height:100%;border-radius:3px}
#wb-rows .wbx-flowb .wbx-bar{display:flex}
#wb-rows .wbx-bar-up{background:var(--wbx-up);margin-right:auto}
#wb-rows .wbx-bar-down{background:var(--wbx-down);margin-left:auto}
#wb-rows .wbx-cbar{height:8px;border-radius:4px;margin:3px 0 1px}
#wb-rows .wbx-cbar i{border-radius:4px;margin:0}
#wb-rows .wbx-px{display:flex;flex-direction:column;align-items:flex-end;gap:1px;font-variant-numeric:tabular-nums}
#wb-rows .wbx-lim{display:flex;flex-direction:column;align-items:flex-end;gap:1px;white-space:nowrap;min-width:max-content}
#wb-rows .wbx-px b{font-size:14px;font-weight:700}
#wb-rows .wbx-px small{font-size:11.5px;font-weight:600}
#wb-rows .wbx-up{color:var(--wbx-up)!important}
#wb-rows .wbx-down{color:var(--wbx-down)!important}
#wb-rows .wbx-flat{color:var(--wbx-soft)!important}
#wb-rows .wbx-selrow{display:grid;grid-template-columns:repeat(3,1fr);gap:8px;margin:0 0 8px}
#wb-rows .wbx-sel{appearance:none;display:flex;align-items:center;justify-content:center;margin:0!important;min-height:0!important;height:auto!important;border:0!important;box-shadow:inset 0 0 0 1px var(--wbx-line)!important;background:var(--wbx-card)!important;color:var(--wbx-soft)!important;border-radius:999px!important;padding:9px 6px!important;font:inherit;font-size:14px;cursor:pointer;white-space:nowrap}
#wb-rows .wbx-sel b{font-size:11.5px;opacity:.7;margin-left:4px}
#wb-rows .wbx-sel.on{background:var(--wbx-ink)!important;color:var(--st-page,#fff)!important;box-shadow:none!important;font-weight:600}
#wb-rows .wbx-crow{display:grid!important;grid-template-columns:24px minmax(0,1fr) 76px;gap:8px;align-items:center}
#wb-rows .wbx-rk{font-size:13px;font-weight:700;color:var(--wbx-faint);text-align:center}
#wb-rows .wbx-rk.top{color:var(--wbx-accent);font-size:15px}
#wb-rows .wbx-rk i{display:block;width:9px;height:9px;border-radius:50%;margin:0 auto;background:currentColor}
#wb-rows .wbx-dots{display:flex;align-items:center;gap:2px;font-size:11px;color:var(--wbx-soft)}
#wb-rows .wbx-dots s{display:block;width:9px;height:9px;border-radius:2.5px;background:var(--wbx-line);text-decoration:none}
#wb-rows .wbx-dots s.up{background:var(--wbx-up)}
#wb-rows .wbx-dots s.dn{background:var(--wbx-down)}
#wb-rows .wbx-dots em{font-style:normal;margin-left:6px}
#wb-rows .wbx-amt{display:flex;flex-direction:column;align-items:flex-end;font-variant-numeric:tabular-nums;min-width:0}
#wb-rows .wbx-amt b{font-size:17px;font-weight:700;white-space:nowrap}
#wb-rows .wbx-amt u{text-decoration:none;font-size:12px}
#wb-rows .wbx-amt small{font-size:10.5px;color:var(--wbx-faint);white-space:nowrap}
#wb-rows .wbx-shiftrow .wbx-amt b{font-size:14px}
#wb-rows .wbx-more{appearance:none;width:100%;margin:10px 0 0!important;min-height:0!important;border:1px dashed var(--wbx-line)!important;background:transparent!important;color:var(--wbx-soft)!important;border-radius:14px!important;padding:11px!important;font:inherit;font-size:13px;cursor:pointer}
html body#stockbot-app[data-app-view] #stockbot-shell #app-page-content #stockbot-workbench.wbx-own #wb-mobile-sort,html body#stockbot-app[data-app-view] #stockbot-shell #app-page-content #stockbot-workbench.wbx-own #wb-filter,html body .wb-shell.wbx-own #wb-mobile-sort,html body #app-page-content .wb-shell.wbx-own #wb-mobile-sort,html body .wb-shell.wbx-own #wb-filter{display:none!important}
#wb-rows .wbx-item{border-top:1px solid var(--wbx-tint)}
#wb-rows .wbx-list>.wbx-item:first-child{border-top:0}
#wb-rows .wbx-item>.wbx-card{border-top:0!important}
#wb-rows .wbx-rich{display:grid!important;grid-template-columns:minmax(0,1fr) 68px;gap:11px;align-items:start;padding:13px 12px!important}
#wb-rows .wbx-ring2{width:44px;height:44px;border-radius:50%;display:grid;place-items:center;background:conic-gradient(var(--c,var(--wbx-accent)) calc(var(--p,0)*1%),var(--wbx-line) 0)}
#wb-rows .wbx-ring2 i{width:35px;height:35px;border-radius:50%;background:var(--wbx-card);display:grid;place-items:center;font-style:normal;font-size:16px;font-weight:800;color:var(--wbx-ink)}
#wb-rows .wbx-ring2.wbx-ring-off{background:var(--wbx-line)}
#wb-rows .wbx-ring2.wbx-ring-off i{font-size:9px;font-weight:600;color:var(--wbx-faint)}
#wb-rows .wbx-rich .wbx-cells{display:grid;grid-template-columns:repeat(3,1fr);gap:4px;margin-top:7px}
#wb-rows .wbx-rich .wbx-cells span{display:block;min-width:0}
#wb-rows .wbx-rich .wbx-cells em{display:block;font-style:normal;font-size:10.5px!important;font-weight:400!important;color:var(--wbx-faint)!important}
#wb-rows .wbx-rich .wbx-cells b{display:block;font-size:14px!important;font-weight:700!important;color:var(--wbx-ink)!important;margin-top:1px;font-variant-numeric:tabular-nums;white-space:nowrap}
#wb-rows .wbx-seg{display:flex;height:5px;border-radius:3px;overflow:hidden;background:var(--wbx-tint);margin:9px 0 0;gap:1px}
#wb-rows .wbx-seg i{display:block;height:100%}
#wb-rows .wbx-s-mom,#wb-rows .wbx-s-trend{background:#1F5A85}
#wb-rows .wbx-s-rev,#wb-rows .wbx-s-pos{background:#2E9E8F}
#wb-rows .wbx-s-val,#wb-rows .wbx-s-vol{background:#E0A030}
#wb-rows .wbx-s-chip,#wb-rows .wbx-s-bo{background:#7A5CC9}
#wb-rows .wbx-dots2{display:flex;align-items:center;gap:2px;margin-top:8px}
#wb-rows .wbx-dots2 s{display:block;width:8px;height:8px;border-radius:2px;background:var(--wbx-line);text-decoration:none}
#wb-rows .wbx-dots2 s.on{background:var(--wbx-up)}
#wb-rows .wbx-dots2 em{font-style:normal;font-size:11px!important;font-weight:400!important;color:var(--wbx-soft)!important;margin-left:6px;white-space:nowrap}
#wb-rows .wbx-tags{display:flex;flex-wrap:wrap;gap:5px;margin-top:7px}
#wb-rows .wbx-tags span{font-size:11px!important;font-weight:400!important;line-height:1.5;padding:1px 9px;border-radius:999px;background:#E4EEF7;color:#2D5E86}
#wb-rows .wbx-tags .gold{background:#F7EBD2;color:#7A5712}
#wb-rows .wbx-tags .warn{background:#FCEBD6;color:#B25E00}
#wb-rows .wbx-rich .wbx-nm b{font-size:16px!important}
#wb-rows .wbx-rich .wbx-nm small{font-size:11px!important;font-weight:400!important;color:var(--wbx-faint)!important}
#wb-rows .wbx-rich .wbx-px{align-items:flex-end;text-align:right}
#wb-rows .wbx-rich .wbx-px b{font-size:15px!important}
#wb-rows .wbx-rich .wbx-px small{font-size:12px!important}
#wb-rows .wbx-spk{display:block;width:64px;height:24px;margin-top:6px}
#wb-rows .wbx-rich .wbx-px .wbx-tv{white-space:nowrap;font-size:10.5px!important;font-weight:400!important;color:var(--wbx-faint)!important;margin-top:3px}
#wb-rows .wbx-legend{display:flex;flex-wrap:wrap;align-items:center;gap:4px 12px;font-size:11.5px;color:var(--wbx-soft);margin:2px 2px 10px}
#wb-rows .wbx-legend s{display:inline-block;width:9px;height:9px;border-radius:3px;margin-right:4px;vertical-align:-1px;text-decoration:none}
#wb-rows .wbx-legend em{font-style:normal;color:var(--wbx-faint)}
#wb-rows .wbx-moredet{margin-top:10px}
#wb-rows .wbx-moredet>summary{cursor:pointer;padding:11px;text-align:center;font-size:13px;color:var(--wbx-soft);border:1px dashed var(--wbx-line);border-radius:14px;list-style:none;margin-bottom:10px}
#wb-rows .wbx-moredet>summary::-webkit-details-marker{display:none}
#wb-rows .wbx-empty{display:flex;flex-direction:column;gap:4px;align-items:center;text-align:center;padding:34px 14px;color:var(--wbx-soft)}
#wb-rows .wbx-empty b{font-size:15px;color:var(--wbx-ink)}
#wb-rows .wbx-empty small{font-size:12.5px;line-height:1.55}
#wb-detail .wbk{--up:var(--st-up,#D12C2F);--down:var(--st-down,#0F9D63);--ink:var(--st-ink,#13283B);--soft:var(--st-ink-soft,#4D6074);--faint:var(--st-ink-faint,#6B7F92);--line:var(--st-line,#E1E7ED);--tint:var(--st-soft,#EEF2F5);--card:var(--st-surface,#fff);--navy:var(--st-accent,#1F5A85);--amber:#D9922A;--purple:#7A5CC9;color:var(--ink);font-variant-numeric:tabular-nums}
#wb-detail .wbk-card{display:block;background:var(--card);border-radius:20px;padding:16px 14px;margin:0 0 12px;box-shadow:var(--st-shadow,0 1px 2px rgba(16,40,64,.04),0 6px 18px rgba(16,40,64,.05))}
#wb-detail .wbk-head{display:flex;justify-content:space-between;align-items:flex-start;gap:10px}
#wb-detail .wbk-head h3{margin:0;font-size:22px!important;font-weight:700!important;line-height:1.3;color:var(--ink)!important}
#wb-detail .wbk-head h3 small{margin-left:6px;font-size:13px!important;font-weight:400!important;color:var(--faint)!important}
#wb-detail .wbk-head p{margin:2px 0 0;font-size:12.5px!important;line-height:1.5;color:var(--faint)!important}
#wb-detail .wbk-price{text-align:right;flex:none}
#wb-detail .wbk-price b{display:block;font-size:27px!important;font-weight:700!important;line-height:1.15;color:var(--ink)!important}
#wb-detail .wbk-price span{font-size:14px!important;font-weight:700!important;color:var(--soft)}
#wb-detail .wbk .up{color:var(--up)!important}
#wb-detail .wbk .down{color:var(--down)!important}
#wb-detail .wbk .warn{color:var(--st-warn,#B25E00)!important;font-weight:700!important}
#wb-detail .wbk-verdict{margin:12px 0;min-height:48px;font-size:17px!important;font-weight:700;line-height:1.4;color:var(--ink)}
#wb-detail .wbk-verdict small{display:block;margin-top:2px;font-size:13px!important;font-weight:400!important;line-height:1.5;color:var(--soft)!important}
#wb-detail .wbk-ctl{display:flex;justify-content:space-between;align-items:center;margin-bottom:4px}
#wb-detail .wbk-legend{font-size:12px;color:var(--soft)}
#wb-detail .wbk-legend span{margin-right:12px;white-space:nowrap}
#wb-detail .wbk-legend s{display:inline-block;width:14px;height:3px;border-radius:2px;margin-right:4px;vertical-align:3px}
#wb-detail .wbk-key{display:flex;flex-wrap:wrap;align-items:center;gap:6px 14px;margin:6px 0 10px;font-size:12px;font-weight:500;color:var(--soft)}#wb-detail .wbk-key span{display:inline-flex;gap:1px}#wb-detail .wbk-key svg{width:15px;height:17px;fill:currentColor}#wb-detail .wbk-key span.up{color:var(--up)!important;-webkit-text-fill-color:var(--up)!important}#wb-detail .wbk-key span.down{color:var(--down)!important;-webkit-text-fill-color:var(--down)!important}#wb-detail .wbk-key s{width:16px;border-top:2px dashed}#wb-detail .wbk-key s.solid{border-top:3px solid}#wb-detail .wbk-key s.thin{border:0;height:2px}#wb-detail .wbk-key em{display:inline-flex;align-items:center;gap:4px;font-style:normal;white-space:nowrap}#wb-detail .wbk-key s.navy{border-color:var(--navy)}#wb-detail .wbk-key s.up{border-color:var(--up)}#wb-detail .wbk-key s.down{border-color:var(--down)}#wb-detail .wbk-bg-navy{background:var(--navy)}#wb-detail .wbk-bg-amber{background:var(--amber)}#wb-detail .wbk-bg-purple{background:var(--purple)}
#wb-detail .wbk-range{display:flex;background:var(--tint);border-radius:10px;padding:2px}
#wb-detail .wbk-range button,#wb-detail .wbk-subs button{appearance:none;margin:0!important;border:0!important;box-shadow:none!important;background:transparent!important;font:inherit;font-weight:400!important;color:var(--soft)!important;cursor:pointer;touch-action:manipulation}
#wb-detail .wbk-range button{min-width:44px;min-height:32px!important;height:32px!important;padding:0 8px!important;border-radius:8px!important;font-size:12.5px!important}
#wb-detail .wbk-range button[aria-pressed=true]{background:var(--card)!important;color:var(--ink)!important;font-weight:700!important;box-shadow:0 1px 2px rgba(16,40,64,.14)!important}
#wb-detail .wbk-canvas{height:400px;overflow:hidden}
#wb-detail .wbk-canvas svg{display:block;max-width:none}
#wb-detail .wbk-subs{display:grid;grid-template-columns:32px repeat(4,minmax(0,1fr));gap:6px;align-items:center;margin-top:10px;font-size:12.5px;color:var(--faint)}
#wb-detail .wbk-subs button:nth-of-type(4n+1){grid-column-start:2}
#wb-detail .wbk-subs button{min-height:34px!important;height:34px!important;padding:0 4px!important;border-radius:999px!important;font-size:12.5px!important;background:var(--tint)!important}
#wb-detail .wbk-subs button[aria-pressed=true]{background:var(--ink)!important;color:var(--card)!important;font-weight:700!important}
#wb-detail .wbk-t{font-size:11px;fill:var(--faint);font-weight:400}
#wb-detail .wbk-soft{font-size:11.5px;fill:var(--soft)}
#wb-detail .wbk-b{font-weight:700}
#wb-detail .wbk-pill{font-size:10.5px}
#wb-detail .wbk-halo{paint-order:stroke;stroke:var(--card);stroke-width:3px;stroke-linejoin:round}
#wb-detail .wbk-canvas .wbk-white{fill:#fff}
#wb-detail .wbk-f-up{fill:var(--up)}#wb-detail .wbk-f-down{fill:var(--down)}#wb-detail .wbk-f-navy{fill:var(--navy)}#wb-detail .wbk-f-purple{fill:var(--purple)}#wb-detail .wbk-f-soft{fill:var(--soft)}
#wb-detail .wbk-s-up{stroke:var(--up)}#wb-detail .wbk-s-down{stroke:var(--down)}#wb-detail .wbk-s-navy{stroke:var(--navy)}#wb-detail .wbk-s-amber{stroke:var(--amber)}#wb-detail .wbk-s-purple{stroke:var(--purple)}#wb-detail .wbk-s-mute{stroke:var(--faint);stroke-width:1.1}
#wb-detail .wbk-line{fill:none;stroke-width:1.6;stroke-linejoin:round}
#wb-detail .wbk-line.wbk-s-mute{stroke-width:1.1}
#wb-detail .wbk-pale{opacity:.32}#wb-detail .wbk-mid{opacity:.45}
#wb-detail .wbk-grid{stroke:var(--tint)}
#wb-detail .wbk-zero{stroke:var(--line)}
#wb-detail .wbk-dash{stroke-dasharray:3 3}
#wb-detail .wbk-arrow{stroke:var(--card,#fff);stroke-width:2;paint-order:stroke}#wb-detail .wbk-level{stroke:var(--navy);stroke-width:1.3;stroke-dasharray:4 3}
#wb-detail .wbk-guide{stroke:var(--navy);stroke-dasharray:2 3}
#wb-detail .wbk-band{fill:var(--up);opacity:.07}
#wb-detail .wbk-channel{fill:var(--navy);opacity:.07}
#wb-detail .wbk-f-amber{fill:var(--st-warn,#B25E00)}
#wb-detail .wbk-dot{fill:var(--card);stroke-width:2.2}
#wb-detail .wbk-h{display:flex;justify-content:space-between;align-items:baseline;gap:8px;margin:0 0 4px;font-size:16px!important;font-weight:700!important;color:var(--ink)!important}
#wb-detail .wbk-h small{font-size:13px!important;font-weight:700!important;color:var(--navy)!important;white-space:nowrap}
#wb-detail .wbk-meter{position:relative;margin:16px 0 7px}
#wb-detail .wbk-meter div{display:flex;gap:2px;height:12px;border-radius:6px;overflow:hidden}
#wb-detail .wbk-meter i{background:#8FB8D6}#wb-detail .wbk-meter i:nth-child(2){background:#F0D3A0}#wb-detail .wbk-meter i:nth-child(3){flex:1;background:#E59A45}
#wb-detail .wbk-meter u{position:absolute;top:-3px;width:18px;height:18px;margin-left:-9px;border-radius:50%;background:#fff;border:5px solid #13283B}
#wb-detail .wbk-zones{display:flex;font-size:12px;line-height:1.5;color:var(--soft)}
#wb-detail .wbk-zones b{display:block;font-size:12.5px!important;font-weight:400!important;color:var(--soft)!important}
#wb-detail .wbk-zones .on b{font-weight:700!important;color:var(--ink)!important}
#wb-detail .wbk-foot{margin:8px 0 0;font-weight:400!important;font-size:12.5px!important;line-height:1.5;color:var(--soft)!important}
#wb-detail .wbk-checks{list-style:none;margin:0;padding:0}
#wb-detail .wbk-checks li{display:grid;grid-template-columns:20px minmax(0,1fr) auto;gap:10px;padding:10px 0;margin:0;border-top:1px solid var(--tint);align-items:start}
#wb-detail .wbk-checks li:first-child{border-top:0}
#wb-detail .wbk-checks li:last-child{padding-bottom:0}
#wb-detail .wbk-checks i{width:20px;height:20px;margin-top:1px;border-radius:50%;display:grid;place-items:center;box-shadow:inset 0 0 0 1.6px var(--faint)}
#wb-detail .wbk-checks .ok i{background:var(--navy);box-shadow:none}
#wb-detail .wbk-checks b{display:block;font-size:14.5px!important;font-weight:700!important;color:var(--faint)!important}
#wb-detail .wbk-checks .ok b{color:var(--ink)!important}
#wb-detail .wbk-checks p{margin:0;font-size:12.5px!important;line-height:1.5;color:var(--soft)!important}
#wb-detail .wbk-checks em{margin-top:2px;font-style:normal;font-size:12.5px;color:var(--faint);white-space:nowrap}
#wb-detail .wbk-score{display:flex;gap:14px;align-items:center}
#wb-detail .wbk-score>div{flex:1;min-width:0}
#wb-detail .wbk-ring{width:64px;height:64px;flex:none;border-radius:50%;display:grid;place-items:center;background:conic-gradient(var(--navy) calc(var(--p)*1%),var(--line) 0)}
#wb-detail .wbk-ring i{width:51px;height:51px;border-radius:50%;background:var(--card);display:grid;place-items:center;font-style:normal;font-size:22px;font-weight:700;color:var(--ink)}
#wb-detail .wbk-ring i.off{font-size:12px;font-weight:400}
#wb-detail .wbk-seg{display:flex;gap:2px;height:10px;border-radius:5px;overflow:hidden;background:var(--tint)}
#wb-detail .wbk-score p{display:flex;flex-wrap:wrap;gap:4px 12px;margin:9px 0 0;font-size:12.5px!important;color:var(--soft)!important}
#wb-detail .wbk-score s{display:inline-block;width:9px;height:9px;border-radius:3px;margin-right:4px}
#wb-detail .wbk-c-mom,#wb-detail .wbk-c-trend{background:#1F5A85}#wb-detail .wbk-c-rev,#wb-detail .wbk-c-pos{background:#2E9E8F}#wb-detail .wbk-c-val,#wb-detail .wbk-c-vol{background:#E0A030}#wb-detail .wbk-c-chip,#wb-detail .wbk-c-bo{background:#7A5CC9}
#wb-detail .wbk-verdict:empty{display:none}
#wb-detail .wbv-wait{height:132px;margin-top:14px;display:flex;align-items:center;justify-content:center;border-radius:14px;background:var(--tint);font-size:14px;color:var(--soft);animation:wbv-wait 1.4s ease-in-out infinite alternate}
#wb-detail .wbv-wait.off{height:auto;padding:16px;flex-direction:column;gap:10px;animation:none}
#wb-detail .wbv-wait button{min-height:40px;padding:0 18px;border:0;border-radius:999px;background:var(--card);color:var(--ink);font:inherit;cursor:pointer}
@keyframes wbv-wait{from{opacity:.55}to{opacity:1}}
#wb-detail .wbk .wbv-up{color:var(--up)!important}#wb-detail .wbk .wbv-down{color:var(--down)!important}#wb-detail .wbk .wbv-navy{color:var(--navy)!important}#wb-detail .wbk .wbv-warn{color:var(--st-warn,#B25E00)!important}#wb-detail .wbk .wbv-soft{color:var(--soft)!important}
#wb-detail .wbv-pillars{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));padding-top:12px;border-top:1px solid var(--tint)}
#wb-detail .wbv-pillars div+div{padding-left:12px;border-left:1px solid var(--tint)}
#wb-detail .wbv-pillars span{display:block;font-size:12.5px;color:var(--soft)}
#wb-detail .wbv-pillars b{display:block;margin:1px 0;font-size:20px!important;font-weight:700!important;line-height:1.35;white-space:nowrap}
#wb-detail .wbv-pillars small{display:block;font-size:12px!important;font-weight:400!important;color:var(--faint)!important;white-space:nowrap}
#wb-detail .wbv-card h5{display:flex;justify-content:space-between;align-items:baseline;margin:16px 0 8px;font-size:13.5px!important;font-weight:700!important;color:var(--ink)!important}
#wb-detail .wbv-card h5 small{font-size:12px!important;font-weight:400!important;color:var(--faint)!important}
#wb-detail .wbv-bars div{display:grid;grid-template-columns:74px minmax(0,1fr) 62px;gap:10px;align-items:center;padding:4px 0;font-size:13px;color:var(--soft)}
#wb-detail .wbv-bars i{display:block;height:12px;border-radius:6px;background:var(--tint);overflow:hidden}
#wb-detail .wbv-bars u{display:block;height:100%;border-radius:6px;background:var(--faint);opacity:.55;transform-origin:0 50%;animation:wbv-in .42s cubic-bezier(.22,.8,.26,1) both}
#wb-detail .wbv-bars u.me{background:var(--navy);opacity:1}
#wb-detail .wbv-bars b{font-size:13.5px!important;font-weight:700!important;text-align:right;color:var(--ink)!important}
@keyframes wbv-in{from{transform:scaleX(0)}}
#wb-detail .wbv-band{position:relative;height:12px;margin:12px 9px 8px;border-radius:6px;background:linear-gradient(90deg,#8FB8D6,#E3E3DA 50%,#E59A45)}
#wb-detail .wbv-band i{position:absolute;top:-2px;width:2px;height:16px;margin-left:-1px;background:var(--card)}
#wb-detail .wbv-band u{position:absolute;top:-3px;width:18px;height:18px;margin-left:-9px;border-radius:50%;background:#fff;border:5px solid #13283B}
#wb-detail .wbv-ends{position:relative;display:flex;justify-content:space-between;font-size:12px;color:var(--soft)}
#wb-detail .wbv-ends span:nth-child(2){position:absolute;transform:translateX(-50%);text-align:center}#wb-detail .wbv-ends span:last-child{text-align:right}
#wb-detail .wbv-ends b{display:block;font-size:12.5px!important;font-weight:400!important;color:var(--ink)!important}
#wb-detail .wbv-rows{margin-top:14px;border-top:1px solid var(--tint)}
#wb-detail .wbv-row{margin:0;padding:0;border:0;border-bottom:1px solid var(--tint);background:none}
#wb-detail .wbv-row:last-child{border-bottom:0}
#wb-detail .wbv-row summary{display:grid;grid-template-columns:minmax(0,1fr) auto 62px 10px;gap:2px 10px;align-items:center;padding:11px 0!important;margin:0;list-style:none;cursor:pointer;touch-action:manipulation}
#wb-detail .wbv-card summary::-webkit-details-marker{display:none}
#wb-detail .wbv-card summary::after{content:"";position:static!important;flex:none;width:7px;height:7px;margin-left:1px;border:solid var(--faint);border-width:0 1.8px 1.8px 0;transform:translateY(-2px) rotate(45deg);transition:transform .2s}
/* 全站的 details 會自動幫標題留箭頭的位置，這裡箭頭自己排，不用再留 */
#stockbot-app #app-page-content #wb-detail .wbv-card details.ui-disclosure>summary.ui-disclosure-summary{padding-right:2px!important}
#wb-detail .wbv-card [open]>summary::after{transform:translateY(2px) rotate(225deg)}
#wb-detail .wbv-row summary::after{grid-column:4;grid-row:1}
#wb-detail .wbv-row b{font-size:14.5px!important;font-weight:700!important;color:var(--ink)!important}
#wb-detail .wbv-row span{font-size:14.5px;color:var(--ink)}
#wb-detail .wbv-row em{font-style:normal;font-size:13px;font-weight:700;text-align:right;white-space:nowrap}
#wb-detail .wbv-row small{grid-column:1/-1;font-size:12.5px!important;font-weight:400!important;line-height:1.5;color:var(--soft)!important}
#wb-detail .wbv-card details p{margin:0 0 10px;font-size:13.5px!important;font-weight:400!important;line-height:1.65;color:var(--soft)!important}
#wb-detail .wbv-facts{display:flex;flex-wrap:wrap;gap:8px 22px;margin:8px 0 12px}
#wb-detail .wbv-facts span{display:block;font-size:12.5px;color:var(--soft)}
#wb-detail .wbv-facts b{font-size:17px!important;font-weight:700!important;color:var(--ink)}
#wb-detail .wbv-key{display:flex;justify-content:flex-end;gap:14px;font-size:12px;color:var(--soft)}
#wb-detail .wbv-key s{display:inline-block;width:9px;height:9px;border-radius:3px;margin-right:4px}
#wb-detail .wbv-k-last{background:#B9C7D3}#wb-detail .wbv-k-now{background:var(--navy)}
#wb-detail .wbv-svg{display:block;width:100%;height:auto;margin-top:4px;overflow:visible}
#wb-detail .wbv-b-last{fill:#B9C7D3}#wb-detail .wbv-b-now{fill:var(--navy)}#wb-detail .wbv-b-loss{fill:var(--down)}
#wb-detail .wbv-t{font-size:11px;fill:var(--faint)}
#wb-detail .wbv-t-up{fill:var(--up);font-weight:700}#wb-detail .wbv-t-down{fill:var(--down);font-weight:700}#wb-detail .wbv-t-ink{fill:var(--ink);font-weight:700}
#wb-detail .wbv-line{margin:10px 0 0;font-size:13.5px!important;color:var(--ink)!important}
#wb-detail .wbv-margins{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px}
#wb-detail .wbv-margins b{display:block;font-size:12.5px!important;font-weight:400!important;color:var(--soft)!important}
#wb-detail .wbv-margins span{display:block;font-size:17px;font-weight:700;color:var(--ink);white-space:nowrap}
#wb-detail .wbv-margins em{margin-left:5px;font-style:normal;font-size:12px;font-weight:700}
#wb-detail .wbv-margins small{display:block;margin-top:2px;font-size:11.5px!important;font-weight:400!important;line-height:1.5;color:var(--faint)!important}
#wb-detail .wbv-more{margin:14px 0 0;padding:0;border:0;border-top:1px solid var(--tint);background:none}
#wb-detail .wbv-more summary{display:flex;justify-content:space-between;align-items:center;padding:12px 2px 0 0!important;margin:0;list-style:none;font-size:13.5px;font-weight:400;color:var(--navy);cursor:pointer}
#wb-detail .wbv-more summary+p{margin-top:10px}
/* 轉折、籌碼內頁 */
#wb-detail .wbf-up{fill:var(--up)}#wb-detail .wbf-down{fill:var(--down)}#wb-detail .wbf-soft{fill:var(--faint)}#wb-detail .wbf-pale{opacity:.38}
#wb-detail .wbf-zero{stroke:var(--faint);stroke-width:1;opacity:.5;vector-effect:non-scaling-stroke}
#wb-detail .wbf-zone{fill:var(--tint)}#wb-detail .wbf-avg{stroke:var(--navy);stroke-width:1.8;stroke-dasharray:4 3}
#wb-detail .wbf-people{margin-top:10px;border-top:1px solid var(--tint)}
#wb-detail .wbf-people>div{display:grid;grid-template-columns:minmax(0,1fr) 84px 84px 58px;gap:8px;align-items:baseline;padding:9px 0;border-bottom:1px solid var(--tint);font-size:14px;text-align:right}
#wb-detail .wbf-people>div:last-child{border-bottom:0;padding-bottom:0}
#wb-detail .wbf-people .wbf-th{padding:8px 0 4px;border:0;font-size:12px;color:var(--faint)}
#wb-detail .wbf-people b{font-size:14.5px!important;font-weight:700!important;text-align:left;color:var(--ink)!important}
#wb-detail .wbf-people span{white-space:nowrap}
#wb-detail .wbf-people em{font-style:normal;font-size:13px;font-weight:700;white-space:nowrap}
#wb-detail .wbf-road{position:relative;height:10px;margin:16px 9px 10px;border-radius:5px;background:var(--tint)}
#wb-detail .wbf-road u,#wb-detail .wbf-road i,#wb-detail .wbf-keys s{display:block;box-sizing:border-box;border-radius:50%;background:#fff;border:5px solid #13283B}
#wb-detail .wbf-road u,#wb-detail .wbf-road i{position:absolute;top:-4px;width:18px;height:18px;margin-left:-9px}
#wb-detail .wbf-road i,#wb-detail .wbf-keys s.a{border-color:#E59A45}
#wb-detail .wbf-keys{display:flex;flex-wrap:wrap;gap:4px 18px;font-size:13px;color:var(--soft)}
#wb-detail .wbf-keys s{display:inline-block;width:12px;height:12px;border-width:3.5px;margin-right:5px;vertical-align:-1px}
#wb-detail .wbf-next{list-style:none;margin:14px 0 0;padding:0;border-top:1px solid var(--tint)}
#wb-detail .wbf-next li{margin:0;padding:10px 0;border-bottom:1px solid var(--tint)}
#wb-detail .wbf-next li:last-child{border-bottom:0;padding-bottom:0}
#wb-detail .wbf-next b{font-size:14.5px!important;font-weight:700!important;color:var(--ink)!important}
#wb-detail .wbf-next p{margin:1px 0 0;font-size:13px!important;font-weight:400!important;line-height:1.55;color:var(--soft)!important}
#wb-detail .wbf-who>div{display:grid;grid-template-columns:88px minmax(0,1fr) 84px;gap:12px;align-items:center;padding:10px 0;border-bottom:1px solid var(--tint)}
#wb-detail .wbf-who>div:last-child{border-bottom:0}
#wb-detail .wbf-who svg{display:block;width:100%;height:46px}
#wb-detail .wbf-who b{display:block;font-size:14.5px!important;font-weight:700!important;color:var(--ink)!important}
#wb-detail .wbf-who div>small{display:block;font-size:12px!important;font-weight:400!important;color:var(--soft)!important;white-space:nowrap}
#wb-detail .wbf-who span{font-size:15px;font-weight:700;text-align:right;white-space:nowrap}
#wb-detail .wbf-who span small{margin-left:2px;font-size:12px!important;font-weight:400!important}
#wb-detail .wbf-first{margin-top:4px;border-top:0}
#wb-detail .wbf-last>details{margin:0!important;padding:0!important;border:0!important;border-radius:0!important;background:none!important;box-shadow:none!important}
#wb-detail .wbf-last>details+details{margin-top:12px!important;padding-top:12px!important;border-top:1px solid var(--tint)!important}
#wb-detail .wbf-last>details>summary{padding:4px 0!important;background:none!important}
@media (prefers-reduced-motion:reduce){#wb-detail .wbv-wait,#wb-detail .wbv-bars u{animation:none}}
#wb-detail .wbk-loading{height:420px;margin-top:14px;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:4px;border-radius:14px;background:var(--tint)}
#wb-detail .wbk-loading svg{display:block;margin-bottom:12px}
#wb-detail .wbk-loading g{transform-box:fill-box;transform-origin:50% 100%;animation:wbk-grow 2.4s cubic-bezier(.22,.73,.27,1) infinite both}
#wb-detail .wbk-loading b{font-size:15px!important;font-weight:700!important;color:var(--ink)!important}
#wb-detail .wbk-loading b i{font-style:normal;animation:wbk-dot 1.2s infinite both}
#wb-detail .wbk-loading b i:nth-child(2){animation-delay:.2s}#wb-detail .wbk-loading b i:nth-child(3){animation-delay:.4s}
#wb-detail .wbk-loading small{font-size:12.5px!important;font-weight:400!important;color:var(--soft)!important}
@keyframes wbk-grow{0%{transform:scaleY(0);opacity:0}18%,78%{transform:scaleY(1);opacity:1}92%,100%{transform:scaleY(1);opacity:0}}
@keyframes wbk-dot{0%,20%{opacity:.15}50%,100%{opacity:1}}
@media (prefers-reduced-motion:reduce){#wb-detail .wbk-loading g,#wb-detail .wbk-loading b i{animation:none}}
#wb-detail .wbk-tip{padding:2px 0 16px}
#wb-detail .wbk-tip[hidden]{display:none}
#wb-detail .wbk-tip p{margin:0;font-size:14px!important;font-weight:400!important;line-height:1.65;color:var(--ink)!important}
#wb-detail .wbk-play{appearance:none;display:block;width:100%;min-height:0!important;height:auto!important;margin:12px 0!important;padding:10px 8px 8px!important;border:0!important;border-radius:14px!important;background:var(--tint)!important;box-shadow:none!important;font:inherit;cursor:pointer;touch-action:manipulation}
#wb-detail .wbk-play svg{display:block;width:100%;height:auto}
#wb-detail .wbk-play i{display:block;margin-top:4px;font-style:normal;font-size:12px;font-weight:400;text-align:center;color:var(--faint)}
#wb-detail .wbk-play .wbk-zero{stroke:var(--faint);opacity:.5}
#wb-detail .wbk-play .wbk-dot{fill:var(--tint)}
#wb-detail .wbk-haze{opacity:.1}
#wb-detail .wbk-still{opacity:.45}
#wb-detail .wbk-say{font-size:12px;font-weight:700;paint-order:stroke;stroke:var(--tint);stroke-width:3px;stroke-linejoin:round}
#wb-detail .wbk-say.wbk-f-soft{font-weight:400}
#wb-detail .wbk-draw{fill:none;stroke-width:2.2;stroke-linejoin:round;stroke-dasharray:1;stroke-dashoffset:1;animation:wbk-draw 1.8s linear forwards}
#wb-detail .wbk-pop{opacity:0;animation:wbk-pop .28s cubic-bezier(.22,.8,.26,1) forwards}
@keyframes wbk-draw{to{stroke-dashoffset:0}}
@keyframes wbk-pop{from{opacity:0;transform:translateY(4px)}to{opacity:1;transform:none}}
@media (prefers-reduced-motion:reduce){#wb-detail .wbk-draw{animation:none;stroke-dashoffset:0}#wb-detail .wbk-pop{animation:none;opacity:1}}
#wb-detail .wbk-tip dl{margin:0}
#wb-detail .wbk-tip dl div{display:grid;grid-template-columns:78px minmax(0,1fr);gap:10px;padding:5px 0}
#wb-detail .wbk-tip dt{font-size:13.5px;font-weight:700;line-height:1.55;color:var(--ink)}
#wb-detail .wbk-tip dd{margin:0;font-weight:400!important;font-size:13.5px;line-height:1.55;color:var(--soft)}
#wb-detail .wbk-cap{margin:12px 0 0;font-weight:400!important;font-size:13px!important;line-height:1.5;color:var(--soft)!important}
#wb-detail .wbk-cap b{margin-right:6px;font-size:13px!important;font-weight:700!important;color:var(--ink)!important}
#wb-detail .wbk-cap button{appearance:none;display:inline;min-height:0!important;height:auto!important;margin:0 0 0 8px!important;padding:6px 0!important;border:0!important;background:transparent!important;box-shadow:none!important;font:inherit;font-size:13px!important;font-weight:700!important;color:var(--navy)!important;text-decoration:underline;text-underline-offset:3px;cursor:pointer;touch-action:manipulation}
#wb-detail .wbk-cap em{margin-left:8px;font-style:normal;font-weight:700}
#wb-detail .wbk-cap small{display:block;font-size:13px!important;font-weight:400!important;color:var(--soft)!important}
#wb-detail .wbk-tone-up{color:var(--up)!important}#wb-detail .wbk-tone-down{color:var(--down)!important}#wb-detail .wbk-tone-warn{color:var(--st-warn,#B25E00)!important}
#wb-detail .wbk-reads{margin-top:20px}#wb-detail .wbk-reads small{display:flex;gap:10px;font-weight:400!important;color:var(--soft)!important}
#wb-detail .wbk-pt{display:inline-block;width:7px;height:7px;margin-right:4px;border-radius:50%;vertical-align:1px}
#wb-detail .wbk-pt-up{background:var(--up)}#wb-detail .wbk-pt-down{background:var(--down)}#wb-detail .wbk-pt-warn{background:#E59A45}
#wb-detail .wbk-fail{display:flex;flex-direction:column;align-items:center;gap:12px;padding:48px 0;color:var(--soft)}
#wb-detail .wbk-fail button{min-height:40px;padding:0 18px;border:0;border-radius:999px;background:var(--tint);color:var(--ink);font:inherit;font-size:14px;cursor:pointer}
</style>"""
