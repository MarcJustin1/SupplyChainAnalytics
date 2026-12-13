"""PostgreSQL raw staging -> validated Python cleaning -> typed analytics table."""
from getpass import getpass
import math
import pandas as pd
from pandas.api.types import is_bool_dtype, is_integer_dtype, is_float_dtype, is_datetime64_any_dtype
from sqlalchemy import create_engine, text, Text, BigInteger, Float, Boolean, DateTime
from sqlalchemy.engine import URL
from sqlalchemy.exc import OperationalError

def connection_failure_reason(original_error):
    """Classify pre-session failures too: libpq often leaves SQLSTATE unset."""
    state = getattr(original_error, 'sqlstate', None)
    message = str(original_error).lower()
    if state == '3D000' or ('database' in message and 'does not exist' in message):
        reason = 'Database SupplyChainAnalyticsDataCo was not found. Check the exact database name in pgAdmin on this server/port.'
    elif 'no password supplied' in message or 'password is required' in message:
        reason = 'PostgreSQL requires a password, but none reached the driver. Rerun the cell, enter the password in the hidden prompt, and press Enter.'
    elif state in ('28P01', '28000') or 'password authentication failed' in message:
        reason = 'PostgreSQL rejected the login. Enter the password for the postgres account on localhost:5432 (not the pgAdmin application master password). Verify the account/server settings in pgAdmin.'
    elif 'role' in message and 'does not exist' in message:
        reason = 'The PostgreSQL login role was not found. Check that postgres is the username used by your pgAdmin server connection.'
    elif state == '42501' or ('permission denied' in message and 'database' in message):
        reason = 'The account does not have permission to connect to SupplyChainAnalyticsDataCo.'
    elif 'connection refused' in message or 'actively refused' in message:
        reason = 'No PostgreSQL server accepted the connection at localhost:5432. Check that PostgreSQL is running and verify its port in pgAdmin.'
    elif 'timeout' in message or 'timed out' in message:
        reason = 'The connection to localhost:5432 timed out. Verify the server, port, and local connectivity.'
    elif 'no pg_hba.conf entry' in message:
        reason = 'PostgreSQL server authentication rules rejected this connection. Review the exact local server connection configuration with the database administrator.'
    elif 'could not translate host' in message or 'failed to resolve host' in message:
        reason = 'The configured host name could not be resolved. Verify the host setting against pgAdmin.'
    elif 'ssl' in message or 'certificate' in message:
        reason = 'PostgreSQL reported an SSL/certificate connection issue. Match the SSL settings required by your pgAdmin server; do not disable verification without reviewing the configuration.'
    else:
        reason = 'PostgreSQL connection failed before a session was established. Confirm the same host, port, database, and login work in pgAdmin; the current diagnostic could not identify a specific cause.'
    return reason, state

def connect_database():
    """Verify the database, allowing hidden password retries for rejected logins."""
    settings = dict(drivername='postgresql+psycopg', username='postgres', host='localhost',
                    port=5432, database='SupplyChainAnalyticsDataCo')
    print('Connecting to PostgreSQL localhost:5432 / SupplyChainAnalyticsDataCo as postgres')
    print('Use the postgres database account password, not the pgAdmin master password.')
    for attempt in range(1, 4):
        password = getpass(f'PostgreSQL password (hidden; attempt {attempt}/3; press Enter): ')
        if not password:
            if attempt < 3:
                print('No password entered. Enter your database password in the hidden prompt.')
                continue
            raise RuntimeError('No password entered. Rerun this cell and enter your PostgreSQL password in the hidden prompt.')
        engine = create_engine(URL.create(**settings, password=password),
                               connect_args={'connect_timeout': 5}, hide_parameters=True)
        del password
        try:
            with engine.connect() as c:
                actual = c.execute(text('SELECT current_database()')).scalar_one()
            if actual != settings['database']:
                engine.dispose()
                raise RuntimeError('Connected to an unexpected database. Check the shared connection settings.')
        except OperationalError as error:
            engine.dispose()
            reason, state = connection_failure_reason(error.orig)
            rejected_password = state == '28P01' or 'password authentication failed' in str(error.orig).lower()
            if rejected_password and attempt < 3:
                print('PostgreSQL rejected that password. Try the postgres database account password again.')
                continue
            code = f' PostgreSQL error code: {state}.' if state else ''
            raise RuntimeError(reason + code + ' No data was loaded. Correct the settings and rerun this connection cell.') from None
        return engine

def read_staging(engine):
    with engine.connect() as c:
        if c.execute(text("SELECT to_regclass('staging.dataco_raw')")).scalar_one() is None:
            raise RuntimeError('Run notebook 01 first: staging.dataco_raw is missing.')
        # Deterministic order for the snapshot hash; identifiers remain text.
        frame = pd.read_sql_query(text('SELECT * FROM staging.dataco_raw ORDER BY order_item_id'), c).astype('string')
    return frame

def sql_types(frame):
    result = {}
    for column, dtype in frame.dtypes.items():
        if is_bool_dtype(dtype): result[column] = Boolean()
        elif is_integer_dtype(dtype): result[column] = BigInteger()
        elif is_float_dtype(dtype): result[column] = Float(precision=53)
        elif is_datetime64_any_dtype(dtype): result[column] = DateTime(timezone=False)
        else: result[column] = Text()
    return result

def load_analytics(engine, frame):
    if frame['order_item_id'].isna().any() or frame['order_item_id'].duplicated().any():
        raise ValueError('Clean order_item_id must be unique and nonmissing.')
    with engine.begin() as c:
        if c.execute(text("SELECT to_regclass('analytics.order_items_clean')")).scalar_one() is not None:
            raise RuntimeError('analytics.order_items_clean already exists. No replacement or append performed. Use the read-only verification cell to inspect it.')
        c.execute(text('CREATE SCHEMA IF NOT EXISTS analytics'))
        frame.to_sql('order_items_clean', c, schema='analytics', index=False, if_exists='fail', dtype=sql_types(frame), chunksize=5000)
        c.execute(text('ALTER TABLE analytics.order_items_clean ADD PRIMARY KEY (order_item_id)'))
        c.execute(text('CREATE INDEX ON analytics.order_items_clean (order_id)'))
        c.execute(text('CREATE INDEX ON analytics.order_items_clean (order_date_dateorders)'))
        result = dict(c.execute(text('SELECT COUNT(*) AS rows, COUNT(DISTINCT order_id) AS orders, SUM(sales) AS sales, SUM(order_item_total) AS net_sales FROM analytics.order_items_clean')).mappings().one())
        if result['rows'] != len(frame) or result['orders'] != frame['order_id'].nunique():
            raise ValueError('Count reconciliation failed; transaction rolled back.')
        for column, key in [('sales', 'sales'), ('order_item_total', 'net_sales')]:
            if not math.isclose(float(frame[column].sum()), float(result[key]), abs_tol=0.02, rel_tol=0):
                raise ValueError(f'{key} reconciliation failed; transaction rolled back.')
    return result

def read_analytics(engine):
    with engine.connect() as c:
        if c.execute(text("SELECT to_regclass('analytics.order_items_clean')")).scalar_one() is None:
            raise RuntimeError('Run notebook 02 first: analytics.order_items_clean is missing.')
        frame = pd.read_sql_query(text('SELECT * FROM analytics.order_items_clean ORDER BY order_item_id'), c)
    return frame
