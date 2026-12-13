"""Build a public-safe dashboard snapshot from the project's selected local outputs."""
import csv
import json
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
PRED = ROOT / 'outputs/predictive/20261018T092252537290Z'
FORECAST = ROOT / 'outputs/forecasting/20261019T052941808610Z'

def read(path):
    with path.open(encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))

summary = {r['']: r['value'] for r in read(ROOT / 'outputs/understanding/dataset_summary.csv')}
markets = [{k: (r[k] if k == 'market' else float(r[k])) for k in r}
           for r in read(ROOT / 'outputs/understanding/market_summary.csv')]
monthly = [{'month': r['month'], 'orders': int(r['order_id'])}
           for r in read(ROOT / 'outputs/understanding/monthly_orders.csv')]
delivery = []
for r in read(ROOT / 'outputs/understanding/delivery_order_counts.csv'):
    counts = {k: int(v) for k, v in r.items() if k != 'shipping_mode'}
    delivery.append({'mode': r['shipping_mode'], 'counts': counts,
                     'orders': sum(counts.values()), 'late': counts['Late delivery']})

# Regional aggregates count distinct orders and exclude customer/address fields.
seen = {}
with (ROOT / 'data/processed/order_items_clean.csv').open(encoding='utf-8-sig', newline='') as f:
    for r in csv.DictReader(f):
        key = r['order_id']
        current = (r['order_region'], r['delivery_status'])
        if key in seen:
            assert seen[key] == current, 'Inconsistent order-level delivery fields'
        seen[key] = current
regions = defaultdict(lambda: {'orders': 0, 'late': 0})
for region, status in seen.values():
    regions[region]['orders'] += 1
    regions[region]['late'] += status == 'Late delivery'
assert len(seen) == int(summary['orders']) == sum(r['orders'] for r in delivery)

predictions = read(PRED / 'historical_test_predictions.csv')
risk = {}
for market in ['All markets'] + sorted({r['market'] for r in predictions}):
    rows = predictions if market == 'All markets' else [r for r in predictions if r['market'] == market]
    bands = []
    for band in ['Low', 'Medium', 'High']:
        subset = [r for r in rows if r['risk_band'] == band]
        bands.append({'band': band, 'orders': len(subset), 'late': sum(int(r['actual_late']) for r in subset)})
    risk[market] = {'orders': len(rows), 'late': sum(int(r['actual_late']) for r in rows), 'bands': bands,
        'top': [{k: (float(r[k]) if k == 'late_probability' else int(r[k]) if k in ['order_id', 'actual_late'] else r[k])
                 for k in ['order_id', 'shipping_mode', 'market', 'order_region', 'late_probability', 'risk_band', 'actual_late']}
                for r in sorted(rows, key=lambda r: float(r['late_probability']), reverse=True)[:10]]}
assert risk['All markets']['orders'] == 10609
assert risk['All markets']['late'] == 6120

forecast = []
for r in read(FORECAST / 'powerbi_monthly_forecast.csv'):
    projected = r['record_type'] == 'forecast'
    forecast.append({'month': r['month'][:7], 'projected': projected,
        'orders': float(r['forecast_eligible_orders'] if projected else r['actual_eligible_orders']),
        'late': float(r['forecast_late_orders'] if projected else r['actual_late_orders']),
        'rate': float(r['forecast_late_rate'] if projected else r['actual_late_rate'])})
policies = [{k: (v if k == 'policy' else float(v)) for k, v in r.items()}
            for r in read(PRED / 'prescriptive/capacity_10/capacity_sensitivity.csv')]
data = {'summary': summary, 'markets': markets, 'monthly': monthly, 'delivery': delivery,
    'regions': [{'region': k, **v} for k, v in regions.items()], 'risk': risk, 'forecast': forecast,
    'metrics': [{k: (v if k in ['model', 'split'] else float(v)) for k, v in r.items()}
                for r in read(PRED / 'test_metrics.csv')], 'policies': policies,
    'sources': {'predictive': PRED.name, 'forecast': FORECAST.name,
                'descriptive': 'outputs/understanding', 'regional': 'data/processed/order_items_clean.csv'}}
(HERE / 'dist/data.js').write_text('window.DASHBOARD_DATA = ' + json.dumps(data, separators=(',', ':'), allow_nan=False) + ';\n', encoding='utf-8')
print(f'Dashboard snapshot: {len(seen):,} orders; {len(predictions):,} held-out predictions; {len(forecast)} monthly observations/projections.')
