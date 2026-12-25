/* Run with Node.js (development only): node --test tests/test_frontend.mjs */
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';

const source=fs.readFileSync(new URL('../app/web/app.js',import.meta.url),'utf8');
// Suppress browser initialization only: exercise the real UI helpers.
const script=source.split('\n').filter(line=>
  !line.startsWith("$('#login-button').onclick=")&&
  !line.startsWith("authState();api('/health')")&&
  !line.startsWith("document.querySelectorAll('.nav').forEach(")
).join('\n');
const ctx=vm.createContext({sessionStorage:{getItem:()=>null},Intl,URLSearchParams});
vm.runInContext(script,ctx);
const fixture=(margins, end='2026-12-29', loss=0)=>({
  start_date:'2026-10-01',end_date:end,
  monthly_margins:margins.map((margin,i)=>({month:`2026-${10+i}-01`,margin_usd_per_t:margin})),
  base_result:{expected_loss_usd:loss,var95_usd:loss,cvar95_usd:loss}
});
const warning=(d)=>ctx.marginWarning(d);

test('risk and twin horizon selection offers exactly 30, 60 and 90 days',()=>{
  for(const withDate of [true,false]){
    const html=ctx.simulationFields(withDate);
    const select=html.match(/<select name="horizon"[^>]*>(.*?)<\/select>/);
    assert.ok(select);
    assert.deepEqual([...select[1].matchAll(/<option value="(\d+)"/g)].map(x=>x[1]),['30','60','90']);
    assert.match(select[1],/value="90" selected/);
  }
  for(const horizon of ['30','60','90']){
    const result=ctx.sim({elements:{horizon:{value:horizon},simulations:{value:'1000'},seed:{value:'1'}}});
    assert.equal(result.horizon_days,Number(horizon));
  }
});
test('all covered months negative and zero loss: explicit warning',()=>{
  assert.match(warning(fixture([-213.45,-198.85,-221.35])).title,/равны 0/);
});
test('positive margins with zero loss do not cause false warning',()=>{
  assert.equal(warning(fixture([100,120,110])),null);
});
test('mixed margins with positive loss: only negative periods are excluded',()=>{
  const result=warning(fixture([-10,25,-20],'2026-12-29',1000));
  assert.match(result.title,/в части периода/);
  assert.doesNotMatch(result.title,/равны 0/);
});
test('short horizons use covered months rather than all forecast months',()=>{
  assert.match(warning(fixture([-10,30,40],'2026-10-30')).title,/равны 0/);
  assert.equal(warning(fixture([10,-30,-40],'2026-10-30')),null);
  assert.match(warning(fixture([-10,30,-40],'2026-11-29',1000)).title,/в части периода/);
});
test('zero or missing margin alone does not trigger a negative-margin warning',()=>{
  assert.equal(warning(fixture([0,0,0])),null);
  assert.equal(warning(fixture([null,-10,-20])),null);
});
test('inconsistent nonzero output cannot be described as zero loss',()=>{
  assert.doesNotMatch(warning(fixture([-10,-20,-30],'2026-12-29',1)).title,/равны 0/);
});
test('risk renderer places the notice above the KPI cards and omits it for positive margins',()=>{
  let content=[];
  ctx.resultTitle=()=>{};
  ctx.append=(_p,html)=>{content.push(html)};
  ctx.metrics=()=>{content.push('KPI')};
  for(const name of ['bars','table','priceTable','facts','componentTable','warn'])ctx[name]=()=>{};
  ctx.renderRisk({},fixture([-10,-20,-30]));
  assert.match(content[0],/role="status"/);
  assert.match(content[0],/равны 0/);
  assert.equal(content[1],'KPI');
  content=[];
  ctx.renderRisk({},fixture([10,20,30]));
  assert.deepEqual(content,['KPI']);
});

test('November data is the default in the risk form',()=>{
  const html=ctx.simulationFields(true);
  assert.match(html,/value="2026-11-01"/);
  assert.match(html,/ноябрь 2026/);
});

test('dated Netback selects past or future months but never accepts manual CIF',async()=>{
  let html, call, requests=[];
  ctx.scaffold=(h,_b,c)=>{html=h;call=c};
  vm.runInContext("state.regional=[{origin_country:'Saudi Arabia',dest_country:'Brazil'}]",ctx);
  ctx.api=async (...args)=>{requests.push(args);return {}};
  ctx.netback();
  assert.match(html,/value="2026-12"/);
  assert.match(html,/min="2015-04"/);
  assert.match(html,/max="2027-03"/);
  assert.doesNotMatch(html,/name="(?:cif_price|manual|external)/);
  const elements=Object.fromEntries(Object.entries({route:'0',start_month:'2023-10',scenario:'normal',inland:'10',production:'100'}).map(([k,v])=>[k,{value:v}]));
  elements.hormuz={checked:false};
  await call({elements});
  assert.equal(requests[0][0],'/logistics/dated-netback');
  assert.equal(requests[0][2].start_month,'2023-10');
  assert.equal(requests[0][2].production_variable_cost_usd_t,100);
  assert.equal('cif_price_usd_per_t' in requests[0][2],false);
  assert.equal('extra_wait_days' in requests[0][2],false);
  assert.equal('war_gulf_pct' in requests[0][2],false);
  assert.equal(requests[0][3],true);
});
test('risk form has no manual CIF field or request property',()=>{
  let html;
  ctx.scaffold=(h)=>{html=h};
  ctx.risk();
  assert.doesNotMatch(html,/name="cif_price/);
  assert.match(html,/декабрь 2026 — март 2027/);
  assert.match(ctx.risk.toString(),/bindRiskCoverage/);
  assert.doesNotMatch(ctx.risk.toString(),/cif_price_usd_per_t/);
});
test('historical observations show fact without fabricated percentiles',()=>{
  let grid;
  ctx.table=(_p,_title,_headers,rows)=>grid=rows;
  ctx.cifTable({},'CIF',[{target_month:'2023-10-01',source_kind:'actual',point_cif:400,p10:400,p50:400,p90:400},{target_month:'2027-03-01',source_kind:'forecast',point_cif:450,p10:300,p50:420,p90:550}]);
  assert.equal(grid[0][1],'Факт UN Comtrade');
  assert.equal(grid[0][4],'—');assert.equal(grid[0][5],'—');assert.equal(grid[0][6],'—');
  assert.equal(grid[1][1],'Прогноз CIF');
  assert.notEqual(grid[1][4],'—');
});
