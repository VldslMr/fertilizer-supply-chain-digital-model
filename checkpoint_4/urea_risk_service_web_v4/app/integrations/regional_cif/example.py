from logistics_service import market_inputs, quote_route, netback
from json import dumps
m=market_inputs('2026-09')
r=quote_route('Jubail (SA)','Kandla (IN)',bdi=m['bdi'],brent_usd_bbl=m['brent_usd_bbl'],
              scenario='no_red_sea',war_gulf_pct=8.75,war_red_sea_pct=0.4)
print(dumps({'market':m,'quote':r,'netback_demo':netback(basis='CIF',p10=400,p50=460,p90=520,
     delivery_usd_t=r['delivery_usd_t'])},indent=2,ensure_ascii=False))
