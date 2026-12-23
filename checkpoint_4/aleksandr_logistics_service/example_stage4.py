"""Small integration example: historical forecast, not an actual 2026 quote."""
from pprint import pprint
from netback_service import forecast_netback

if __name__=='__main__':
    response=forecast_netback('Saudi Arabia','India','2023-09',
                             war_gulf_pct=.1,cargo_insurance_usd_t=1)
    print('Illustrative delivery USD/t:', round(response['quote']['delivery_usd_t'],2))
    for f in response['forecasts']:
        pprint(dict(target=f['target_month'],horizon=f['horizon'],
                    point_netback=round(f['point_marine_netback'],2),
                    scenarios={k:round(v,2) for k,v in f['marine_netback'].items()}))
