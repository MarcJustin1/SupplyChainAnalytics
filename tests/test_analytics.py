"""Regression coverage for aggregation, provenance, and allocation semantics."""
from pathlib import Path
import hashlib
import sys
import unittest
from uuid import uuid4

import numpy as np
import pandas as pd
from pandas.testing import assert_frame_equal

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))

from predictive_modeling import (prepare_orders, capacity_scenarios,
                                 chronological_split, decision_metrics, score)
from clean_data import clean_data, PRIVATE, NUMERIC, DATES
from monthly_forecasting import (predict_transformed, transform, calibrated_forecast,
                                 backtest, assess_holdout)
from provenance import file_sha256, frame_sha256


def items_fixture():
    rows = []
    for order, status, delivery in [('01', 'COMPLETE', 'Late delivery'),
                                    ('02', 'COMPLETE', 'Shipping on time'),
                                    ('03', 'CANCELED', 'Shipping canceled'),
                                    ('04', 'SUSPECTED_FRAUD', 'Shipping on time')]:
        for category in ['Zebra', 'Apple']:
            rows.append(dict(order_id=order, order_item_id=f'{order}-{category}',
                customer_id='001', order_date_dateorders=pd.Timestamp('2017-01-01'),
                shipping_mode='Standard Class', market='Europe', order_region='West',
                order_country='France', customer_segment='Consumer',
                days_for_shipment_scheduled=4, delivery_status=delivery, order_status=status,
                late_delivery_risk=int(delivery == 'Late delivery'), category_name=category,
                order_item_quantity=2.0, sales=10.0))
    return pd.DataFrame(rows)


def predictions_fixture():
    return pd.DataFrame({
        'order_id': ['b', 'a', 'c', 'd'],
        'order_date_dateorders': ['2017-01-01 08:00', '2017-01-01 08:00',
                                  '2017-01-01 07:00', '2017-01-02 07:00'],
        'actual_late': [1, 0, 0, 1], 'late_probability': [0.9, 0.9, 0.1, 0.7]})


def monthly_fixture():
    volume = np.arange(100, 140)
    late = (volume * 0.4 + np.arange(40) % 4).astype(int)
    return pd.DataFrame({'eligible_orders': volume, 'late_orders': late,
                         'late_rate': late / volume},
                        index=pd.date_range('2015-01-01', periods=40, freq='MS'))


class OrderPreparationTests(unittest.TestCase):
    def test_grain_ties_and_population(self):
        items = items_fixture()
        before = items.copy(deep=True)
        orders, audit = prepare_orders(items)
        self.assertEqual(orders.order_id.tolist(), ['01', '02'])
        self.assertEqual(orders.item_count.tolist(), [2.0, 2.0])
        self.assertEqual(orders.unit_count.tolist(), [4.0, 4.0])
        self.assertEqual(orders.gross_order_sales.tolist(), [20.0, 20.0])
        self.assertEqual(orders.category_count.tolist(), [2.0, 2.0])
        self.assertEqual(orders.dominant_category.tolist(), ['Apple', 'Apple'])
        self.assertEqual(audit.set_index('population').orders.to_dict(), {
            'all_orders': 4, 'canceled_orders': 1, 'suspected_fraud_orders': 1,
            'excluded_union': 2, 'eligible_orders': 2})
        assert_frame_equal(items, before)

    def test_missing_basket_sums_remain_missing(self):
        items = items_fixture()
        items.loc[items.order_id.eq('01'), ['sales', 'order_item_quantity']] = np.nan
        orders, _ = prepare_orders(items)
        self.assertTrue(orders.loc[0, ['gross_order_sales', 'unit_count']].isna().all())

    def test_unused_source_columns_do_not_change_features(self):
        items = items_fixture()
        baseline, _ = prepare_orders(items)
        items['unused_source_field'] = 'unnecessary payload'
        actual, _ = prepare_orders(items)
        assert_frame_equal(actual, baseline)

    def test_ambiguous_keys_and_order_targets_fail(self):
        for field, value in [('order_item_id', 'duplicate'), ('order_id', None),
                              ('late_delivery_risk', 3)]:
            with self.subTest(field=field):
                items = items_fixture()
                items[field] = value
                with self.assertRaises(ValueError):
                    prepare_orders(items)
        items = items_fixture()
        items.loc[0, 'late_delivery_risk'] = 0
        with self.assertRaisesRegex(ValueError, 'conflict'):
            prepare_orders(items)

    def test_chronological_embargo(self):
        orders = pd.DataFrame({'order_id': np.arange(200),
            'order_date_dateorders': pd.date_range('2017-01-01', periods=200),
            'late_delivery_risk': np.arange(200) % 2})
        split, _ = chronological_split(orders)
        for earlier, later in [('train', 'validation'), ('validation', 'test')]:
            last = split.loc[split.split.eq(earlier), 'order_date_dateorders'].max()
            first = split.loc[split.split.eq(later), 'order_date_dateorders'].min()
            self.assertGreater((first - last).days, 14)
        self.assertEqual(split.order_id.nunique(), len(orders))


class CapacityTests(unittest.TestCase):
    def test_deterministic_ties_and_equal_capacity(self):
        source = predictions_fixture()
        before = source.copy(deep=True)
        daily, totals = capacity_scenarios(source, 1)
        rows = daily.set_index(['day', 'policy'])
        day = pd.Timestamp('2017-01-01').date()
        self.assertEqual(rows.loc[(day, 'risk_ranked'), 'actual_late_in_reviewed'], 0)
        self.assertEqual(rows.loc[(day, 'arrival_order'), 'actual_late_in_reviewed'], 0)
        self.assertTrue(daily.reviewed_orders.eq(1).all())
        self.assertEqual(totals.reviewed_orders.tolist(), [2, 2])
        shuffled, _ = capacity_scenarios(source.sample(frac=1, random_state=7), 1)
        assert_frame_equal(shuffled, daily)
        assert_frame_equal(source, before)

    def test_large_capacity_and_zero_late(self):
        source = predictions_fixture()
        _, totals = capacity_scenarios(source, 100)
        self.assertEqual(totals.reviewed_orders.tolist(), [4, 4])
        self.assertEqual(totals.actual_late_in_reviewed.tolist(), [2, 2])
        source['actual_late'] = 0
        _, totals = capacity_scenarios(source, 10)
        self.assertTrue(totals.late_capture_rate.isna().all())

    def test_invalid_capacity(self):
        for value in [0, -1, 1.5, np.nan, np.inf, True, '10', None]:
            with self.subTest(capacity=value), self.assertRaises(ValueError):
                capacity_scenarios(predictions_fixture(), value)

    def test_missing_and_invalid_prediction_fields_fail(self):
        source = predictions_fixture()
        invalid = [source.iloc[:0], source.drop(columns='actual_late')]
        for field, value in [('order_id', None), ('order_date_dateorders', None),
                              ('late_probability', np.nan), ('late_probability', np.inf),
                              ('late_probability', -0.1), ('actual_late', 2)]:
            changed = source.copy()
            changed.loc[0, field] = value
            invalid.append(changed)
        nullable = source.copy()
        nullable['late_probability'] = pd.Series([pd.NA, .9, .1, .7], dtype='Float64')
        invalid.append(nullable)
        for changed in invalid:
            with self.subTest(fields=changed.columns.tolist()), self.assertRaises(ValueError):
                capacity_scenarios(changed, 1)


class ForecastAndScoreTests(unittest.TestCase):
    def test_seasonal_full_year_and_horizon_validation(self):
        history = monthly_fixture()
        for horizon in [1, 3, 12]:
            np.testing.assert_array_equal(
                predict_transformed(history, 'seasonal_naive_12', horizon),
                transform(history)[-12:][:horizon])
        for horizon in [0, -1, 1.5, np.nan, np.inf, True, '3', None, 13]:
            with self.subTest(horizon=horizon), self.assertRaises(ValueError):
                predict_transformed(history, 'seasonal_naive_12', horizon)

    def test_seeded_ranges_and_coherent_counts(self):
        history = monthly_fixture()
        residuals = backtest(history.iloc[:-3], 'last_month')
        first = calibrated_forecast(history, 'last_month', residuals)
        assert_frame_equal(first, calibrated_forecast(history, 'last_month', residuals))
        np.testing.assert_allclose(first.forecast_late_orders,
                                   first.forecast_eligible_orders * first.forecast_late_rate)
        self.assertTrue(first.forecast_late_rate.between(0, 1).all())
        self.assertTrue(first.forecast_late_orders.le(first.forecast_eligible_orders).all())
        for field in ['eligible_orders', 'late_orders', 'late_rate']:
            self.assertTrue(first[field+'_lower95'].le(first[field+'_lower80']).all())
            self.assertTrue(first[field+'_lower80'].le(first[field+'_upper80']).all())
            self.assertTrue(first[field+'_upper80'].le(first[field+'_upper95']).all())

    def test_threshold_reuse_matches_full_scoring(self):
        y = np.array([0, 1, 1, 0, 1, 0])
        p = np.array([0.1, 0.9, 0.6, 0.6, 0.5, 0.2])
        fixed = score(y, p)
        for threshold in np.arange(.10, .91, .05):
            self.assertEqual({**fixed, **decision_metrics(y, p, threshold)}, score(y, p, threshold))

    def test_holdout_underperformance_does_not_reselect(self):
        readiness = assess_holdout([
            {'method': 'seasonal_naive_12', 'late_orders_mae': 215},
            {'method': 'last_month', 'late_orders_mae': 19}], 'seasonal_naive_12')
        self.assertEqual(readiness['status'], 'holdout_underperformance_demo_only')
        self.assertEqual(readiness['selected_late_order_mae'], 215)


class ProvenanceTests(unittest.TestCase):
    def test_streaming_csv_matches_existing_representation(self):
        frame = pd.DataFrame({'text': ['a,b', 'caf\u00e9\nquoted "value"', None],
                              'value': [1.25, np.nan, -2.0]}, index=['a', 'b', 'c'])
        for value in [frame, frame.iloc[:0]]:
            for index in [False, True]:
                expected = hashlib.sha256(value.to_csv(index=index).encode('utf-8')).hexdigest()
                self.assertEqual(frame_sha256(value, index=index), expected)

    def test_streaming_file_matches_source_bytes(self):
        directory = ROOT / 'outputs/code_validation/unit'
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / f'{uuid4().hex}.bin'
        payload = b'\x00source\xff' * 100000
        try:
            path.write_bytes(payload)
            self.assertEqual(file_sha256(path), hashlib.sha256(payload).hexdigest())
        finally:
            path.unlink(missing_ok=True)


class CleaningTests(unittest.TestCase):
    def test_issue_keys_use_positions_with_duplicate_source_index(self):
        row = {field: '0' for field in PRIVATE + NUMERIC}
        row.update({field: '01/01/2017 08:00' for field in DATES})
        row.update(order_id='001', order_item_id='001', customer_id='001', order_customer_id='001',
                   product_card_id='010', order_item_cardprod_id='010', category_id='002',
                   product_category_id='002', delivery_status='Shipping on time',
                   order_status='COMPLETE', shipping_mode='Standard Class', product_description=None,
                   order_item_quantity='2', order_item_product_price='10', sales='20',
                   order_item_total='20', days_for_shipping_real='5', days_for_shipment_scheduled='4')
        source = pd.DataFrame([row, {**row, 'order_id': '002', 'order_item_id': '002'}], index=[7, 7])
        before = source.copy(deep=True)
        root = ROOT / 'outputs/code_validation/unit' / uuid4().hex
        frame, manifest = clean_data(root, raw_frame=source)
        issues = pd.read_csv(root / 'outputs/cleaning/quality_issues.csv', dtype='string')
        self.assertEqual(issues.order_item_id.tolist(), ['001', '002'])
        self.assertEqual(issues.issue.tolist(), ['late_label_vs_shipping_days'] * 2)
        self.assertNotIn('source_csv_line', issues.columns)
        self.assertEqual(manifest['input_rows'], manifest['output_rows'])
        self.assertEqual(manifest['rows_with_quality_issues'], 2)
        self.assertFalse(set(PRIVATE) & set(frame.columns))
        assert_frame_equal(source, before)


if __name__ == '__main__':
    unittest.main()
