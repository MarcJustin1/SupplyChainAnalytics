"""Reproducible, non-destructive preparation of DataCo order-item data."""
from pathlib import Path
import json
import re

import numpy as np
import pandas as pd

from provenance import file_sha256, frame_sha256

ROOT = Path(__file__).resolve().parents[1]
PRIVATE = ['customer_email', 'customer_password', 'customer_fname', 'customer_lname',
           'customer_street', 'customer_zipcode', 'latitude', 'longitude']
NUMERIC = ['days_for_shipping_real', 'days_for_shipment_scheduled', 'benefit_per_order',
           'sales_per_customer', 'late_delivery_risk', 'order_item_discount',
           'order_item_discount_rate', 'order_item_product_price', 'order_item_profit_ratio',
           'order_item_quantity', 'sales', 'order_item_total', 'order_profit_per_order',
           'product_price', 'product_status']
DATES = ['order_date_dateorders', 'shipping_date_dateorders']


def clean_data(root=ROOT, raw_frame=None):
    root = Path(root)
    source = root / 'data/raw/DataCoSupplyChainDataset.csv'
    from_staging = raw_frame is not None
    fingerprint = None if from_staging else file_sha256(source)
    raw = raw_frame.astype('string') if from_staging else pd.read_csv(source, encoding='cp1252', dtype='string')
    staging_hash = frame_sha256(raw) if from_staging else None
    df = raw.copy()
    df.columns = [re.sub(r'[^a-z0-9]+', '_', c.strip().lower()).strip('_') for c in df.columns]
    if not df.columns.is_unique:
        raise ValueError('Normalized column names are ambiguous.')
    required = set(PRIVATE + NUMERIC + DATES + ['order_id', 'order_item_id', 'customer_id',
                   'order_customer_id', 'product_card_id', 'order_item_cardprod_id',
                   'category_id', 'product_category_id', 'delivery_status', 'order_status',
                   'shipping_mode', 'product_description'])
    if required - set(df.columns):
        raise ValueError(f'Missing required columns: {sorted(required - set(df.columns))}')
    # Identifiers and postal codes remain strings; no fabricated zeroes or imputation.
    trimmed = 0
    for col in df:
        before = df[col]
        after = before.str.strip().replace('', pd.NA)
        trimmed += int(before.fillna('').ne(after.fillna('')).sum())
        df[col] = after
    for col in NUMERIC:
        # Malformed numbers raise instead of becoming silent null replacements.
        df[col] = pd.to_numeric(df[col], errors='raise')
        if not np.isfinite(df[col].dropna().astype(float)).all():
            raise ValueError(f'Non-finite numeric values: {col}')
    for col in DATES:
        df[col] = pd.to_datetime(df[col], format='%m/%d/%Y %H:%M', errors='raise')
    for col in ['order_id', 'order_item_id', 'customer_id', 'product_card_id']:
        if df[col].isna().any():
            raise ValueError(f'Missing required key: {col}')
    if df.order_item_id.duplicated().any():
        raise ValueError('Duplicate item keys require review; no rows removed.')
    if df[DATES].isna().any().any():
        raise ValueError('Missing required dates.')

    checks = {}
    def flag(name, condition):
        checks[name] = pd.Series(condition, index=df.index).fillna(True).astype(bool)

    flag('shipping_before_order', df[DATES[1]] < df[DATES[0]])
    flag('customer_key_mismatch', df.customer_id != df.order_customer_id)
    flag('product_key_mismatch', df.product_card_id != df.order_item_cardprod_id)
    flag('category_key_mismatch', df.category_id != df.product_category_id)
    flag('invalid_quantity', df.order_item_quantity.isna() | (df.order_item_quantity <= 0) |
         (df.order_item_quantity % 1 != 0))
    flag('invalid_shipping_days', df.days_for_shipping_real.isna() |
         df.days_for_shipment_scheduled.isna() | (df.days_for_shipping_real < 0) |
         (df.days_for_shipment_scheduled < 0) | (df.days_for_shipping_real % 1 != 0) |
         (df.days_for_shipment_scheduled % 1 != 0))
    flag('invalid_discount_rate', ~df.order_item_discount_rate.between(0, 1))
    flag('invalid_late_delivery_risk', ~df.late_delivery_risk.isin([0, 1]))
    flag('sales_reconciliation', ~np.isclose(df.sales, df.order_item_quantity *
         df.order_item_product_price, atol=0.02, rtol=0))
    flag('net_sales_reconciliation', ~np.isclose(df.order_item_total,
         df.sales - df.order_item_discount, atol=0.02, rtol=0))
    flag('late_label_vs_delivery_status', df.late_delivery_risk.ne(
         df.delivery_status.eq('Late delivery').astype(int)))
    # Diagnostic only: canceled orders can have shipping-day values without a late label.
    flag('late_label_vs_shipping_days', df.late_delivery_risk.ne(
         df.days_for_shipping_real.gt(df.days_for_shipment_scheduled).astype(int)))
    attrs = ['customer_id', *DATES, 'shipping_mode', 'delivery_status', 'order_status',
             'days_for_shipping_real', 'days_for_shipment_scheduled', 'late_delivery_risk']
    conflicts = df.groupby('order_id')[attrs].nunique(dropna=False).gt(1)
    flag('conflicting_order_attributes', df.order_id.isin(conflicts.index[conflicts.any(axis=1)]))
    flags = pd.DataFrame(checks, index=df.index)
    df['has_quality_issue'] = flags.any(axis=1)
    df['order_month'] = df[DATES[0]].dt.strftime('%Y-%m')
    # Original labels and measures retain negative profits and canceled orders.
    dropped = PRIVATE.copy()
    if df.product_description.isna().all():
        dropped.append('product_description')
    df = df.drop(columns=dropped)
    out = root / 'data/processed'
    reports = root / 'outputs/cleaning'
    out.mkdir(parents=True, exist_ok=True)
    reports.mkdir(parents=True, exist_ok=True)
    df.to_csv(out / 'order_items_clean.csv', index=False, date_format='%Y-%m-%d %H:%M:%S')
    # Positions identify flagged cells without stacking every row/check combination.
    row_positions, check_positions = np.nonzero(flags.to_numpy(dtype=bool))
    issues = pd.DataFrame({
        'issue': flags.columns.to_numpy()[check_positions],
        'order_item_id': df.order_item_id.iloc[row_positions].to_numpy(),
        'order_id': df.order_id.iloc[row_positions].to_numpy(),
    })
    if not from_staging:
        issues['source_csv_line'] = row_positions + 2
    issues.to_csv(reports / 'quality_issues.csv', index=False)
    pd.DataFrame({'check': flags.columns, 'flagged_rows': flags.sum().values}).to_csv(
        reports / 'quality_summary.csv', index=False)
    pd.DataFrame({'column': df.columns, 'dtype': df.dtypes.astype(str).values,
                  'missing_count': df.isna().sum().values}).to_csv(reports / 'schema.csv', index=False)
    manifest = {'source_sha256': fingerprint, 'source_encoding': None if from_staging else 'cp1252',
                'source_relation': 'staging.dataco_raw' if from_staging else None,
                'staging_snapshot_sha256': staging_hash,
                'input_rows': len(raw), 'output_rows': len(df), 'output_columns': len(df.columns),
                'rows_removed': 0, 'trimmed_cells': trimmed, 'excluded_columns': dropped,
                'rows_with_quality_issues': int(df.has_quality_issue.sum()),
                'distinct_orders': int(df.order_id.nunique()),
                'sales_total': float(df.sales.sum()), 'net_sales_total': float(df.order_item_total.sum()),
                'checks': {c: int(flags[c].sum()) for c in flags}}
    if not from_staging and file_sha256(source) != fingerprint:
        raise RuntimeError('Source changed during cleaning.')
    (reports / 'manifest.json').write_text(json.dumps(manifest, indent=2), encoding='utf-8')
    return df, manifest


if __name__ == '__main__':
    _, result = clean_data()
    print(json.dumps(result, indent=2))
