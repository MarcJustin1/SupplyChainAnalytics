"""Import the preserved DataCo CSV into PostgreSQL staging in one transaction."""
from pathlib import Path
import re
import pandas as pd
from sqlalchemy import Text, text

def load_source(project_dir):
    source = Path(project_dir) / 'data/raw/DataCoSupplyChainDataset.csv'
    frame = pd.read_csv(source, encoding='cp1252', dtype='string')
    frame.columns = [re.sub(r'[^a-z0-9]+', '_', c.strip().lower()).strip('_') for c in frame.columns]
    if not frame.columns.is_unique:
        raise ValueError('Duplicate column names after normalization.')
    return frame

def import_staging(engine, frame):
    with engine.begin() as connection:
        exists = connection.execute(text("SELECT to_regclass('staging.dataco_raw') IS NOT NULL")).scalar_one()
        if exists:
            raise RuntimeError('staging.dataco_raw already exists. Import stopped; no table was replaced and no rows were appended.')
        connection.execute(text('CREATE SCHEMA IF NOT EXISTS staging'))
        frame.to_sql('dataco_raw', con=connection, schema='staging', if_exists='fail', index=False,
                     dtype={c: Text() for c in frame.columns}, chunksize=5000)
        counts = dict(connection.execute(text("""
            SELECT COUNT(*) AS total_rows,
                   COUNT(DISTINCT order_id) AS distinct_orders,
                   COUNT(DISTINCT order_item_id) AS distinct_order_items
            FROM staging.dataco_raw
        """)).mappings().one())
        expected = {'total_rows': len(frame), 'distinct_orders': frame['order_id'].nunique(),
                    'distinct_order_items': frame['order_item_id'].nunique()}
        if counts != expected:
            raise ValueError(f'Validation failed; transaction rolled back. Expected {expected}; got {counts}.')
    return counts
