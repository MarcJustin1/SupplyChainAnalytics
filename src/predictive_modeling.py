"""Order-level, chronological late-delivery modeling with explicit audit outputs."""
from pathlib import Path
from datetime import datetime, timezone
from numbers import Real
import json
import platform

import joblib
import numpy as np
import pandas as pd
import sklearn
from sklearn.base import clone
from sklearn.calibration import calibration_curve
from sklearn.compose import ColumnTransformer
from sklearn.dummy import DummyClassifier
from sklearn.ensemble import RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.inspection import permutation_importance
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (average_precision_score, roc_auc_score, precision_score,
                            recall_score, f1_score, brier_score_loss, confusion_matrix)
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from provenance import frame_sha256

SEED = 42
TARGET = 'late_delivery_risk'
CATEGORICAL = ['shipping_mode', 'market', 'order_region', 'order_country',
               'customer_segment', 'dominant_category']
NUMERIC = ['days_for_shipment_scheduled', 'item_count', 'unit_count', 'category_count',
           'gross_order_sales', 'order_month_number', 'order_weekday', 'order_hour']
FEATURES = CATEGORICAL + NUMERIC
ORDER_ATTRIBUTES = ['customer_id', 'order_date_dateorders', 'shipping_mode', 'market',
                    'order_region', 'order_country', 'customer_segment',
                    'days_for_shipment_scheduled', 'delivery_status', 'order_status', TARGET]
FORBIDDEN = {'days_for_shipping_real', 'shipping_date_dateorders', 'delivery_status',
             'order_status', TARGET, 'has_quality_issue', 'order_profit_per_order',
             'benefit_per_order', 'sales_per_customer', 'order_item_profit_ratio'}


def prepare_orders(items):
    """Build features strictly from current-order facts, not future customer history."""
    required = set(ORDER_ATTRIBUTES + ['order_id', 'order_item_id', 'category_name',
                                      'order_item_quantity', 'sales'])
    missing = required - set(items)
    if missing:
        raise ValueError(f'Missing fields: {sorted(missing)}')
    # Only order attributes and basket inputs participate in feature preparation.
    columns = list(dict.fromkeys(ORDER_ATTRIBUTES + ['order_id', 'order_item_id',
                         'category_name', 'order_item_quantity', 'sales']))
    df = items[columns].copy()
    if df.order_id.isna().any() or df.order_item_id.isna().any() or df.order_item_id.duplicated().any():
        raise ValueError('Order/item keys must be present and item keys unique.')
    df['order_date_dateorders'] = pd.to_datetime(df.order_date_dateorders, errors='raise')
    for c in ['order_item_quantity', 'sales', 'days_for_shipment_scheduled', TARGET]:
        df[c] = pd.to_numeric(df[c], errors='raise')
    if df.order_date_dateorders.isna().any():
        raise ValueError('Missing order dates prevent chronological evaluation.')
    if not df[TARGET].isin([0, 1]).all():
        raise ValueError('The binary source late label must be 0 or 1 for every row.')
    grouped = df.groupby('order_id', sort=True, observed=True)
    conflicts = grouped[ORDER_ATTRIBUTES].nunique(dropna=False).gt(1)
    if conflicts.any(axis=None):
        raise ValueError('Order attributes conflict across items. Reconcile before modeling.')
    orders = grouped[ORDER_ATTRIBUTES].first()
    rollups = grouped.agg(item_count=('order_item_id', 'size'),
                         category_count=('category_name', 'nunique'))
    sums = grouped[['order_item_quantity', 'sales']].sum(min_count=1).rename(
        columns={'order_item_quantity': 'unit_count', 'sales': 'gross_order_sales'})
    rollups = rollups.join(sums)[['item_count', 'unit_count', 'gross_order_sales', 'category_count']]
    # Dominance is based only on this order's quantities. Ties use category label order.
    category = df.assign(category_name=df.category_name.fillna('Unknown')).groupby(
        ['order_id', 'category_name'], as_index=False, observed=True).order_item_quantity.sum()
    dominant = category.sort_values(['order_id', 'order_item_quantity', 'category_name'],
                                   ascending=[True, False, True]).drop_duplicates('order_id')
    orders = orders.join(rollups).join(dominant.set_index('order_id').category_name.rename('dominant_category'))
    orders['order_month_number'] = orders.order_date_dateorders.dt.month
    orders['order_weekday'] = orders.order_date_dateorders.dt.dayofweek
    orders['order_hour'] = orders.order_date_dateorders.dt.hour
    orders[TARGET] = orders[TARGET].astype(int)
    canceled = (orders.delivery_status.astype('string').str.casefold().eq('shipping canceled') |
                orders.order_status.astype('string').str.upper().isin(['CANCELED', 'CANCELLED']))
    fraud = orders.order_status.astype('string').str.upper().eq('SUSPECTED_FRAUD')
    eligible = ~(canceled | fraud)
    audit = pd.DataFrame({'population': ['all_orders', 'canceled_orders', 'suspected_fraud_orders',
                 'excluded_union', 'eligible_orders'], 'orders': [len(orders), int(canceled.sum()),
                 int(fraud.sum()), int((~eligible).sum()), int(eligible.sum())]})
    result = orders.loc[eligible].reset_index().sort_values(['order_date_dateorders', 'order_id']).reset_index(drop=True)
    for c in CATEGORICAL:
        result[c] = result[c].astype('string').fillna('Unknown').astype(object)
    result[NUMERIC] = result[NUMERIC].astype(float).replace([np.inf, -np.inf], np.nan)
    if FORBIDDEN & set(FEATURES):
        raise AssertionError('Outcome-derived field entered feature allowlist.')
    return result, audit


def chronological_split(orders, gap_days=14):
    days = np.sort(orders.order_date_dateorders.dt.normalize().unique())
    if len(days) < 90:
        raise ValueError('At least 90 distinct order dates are required for this workflow.')
    validation_start = pd.Timestamp(days[int(len(days) * 0.70)])
    test_start = pd.Timestamp(days[int(len(days) * 0.85)])
    date = orders.order_date_dateorders
    gap = pd.Timedelta(days=gap_days)
    split = pd.Series('embargo', index=orders.index)
    split.loc[date < validation_start - gap] = 'train'
    split.loc[(date >= validation_start) & (date < test_start - gap)] = 'validation'
    split.loc[date >= test_start] = 'test'
    result = orders.assign(split=split)
    for name in ['train', 'validation', 'test']:
        part = result[result.split.eq(name)]
        if len(part) == 0 or part[TARGET].nunique() != 2:
            raise ValueError(f'{name} needs records from both classes.')
    summary = result.groupby('split').agg(orders=('order_id', 'size'),
        first_order=('order_date_dateorders', 'min'), last_order=('order_date_dateorders', 'max'),
        late_rate=(TARGET, 'mean')).reset_index()
    return result, summary


def candidates():
    numeric = Pipeline([('impute', SimpleImputer(strategy='median', keep_empty_features=True)),
                        ('scale', StandardScaler())])
    transform = ColumnTransformer([
        ('numeric', numeric, NUMERIC),
        ('categorical', OneHotEncoder(handle_unknown='ignore', min_frequency=10), CATEGORICAL)])
    return {
        'prevalence_baseline': Pipeline([('prepare', clone(transform)), ('model', DummyClassifier(strategy='prior'))]),
        'logistic_regression': Pipeline([('prepare', clone(transform)), ('model', LogisticRegression(max_iter=1500, random_state=SEED))]),
        'random_forest': Pipeline([('prepare', clone(transform)), ('model', RandomForestClassifier(
            n_estimators=120, max_depth=12, min_samples_leaf=20, random_state=SEED, n_jobs=1))])}


def decision_metrics(y, probability, threshold=0.5):
    """Threshold-dependent metrics, separate from probability/ranking metrics."""
    pred = np.asarray(probability) >= threshold
    return {'precision': float(precision_score(y, pred, zero_division=0)),
            'recall': float(recall_score(y, pred, zero_division=0)),
            'f1': float(f1_score(y, pred, zero_division=0)),
            'threshold': float(threshold)}


def score(y, probability, threshold=0.5):
    decisions = decision_metrics(y, probability, threshold)
    return {'average_precision': float(average_precision_score(y, probability)),
            'roc_auc': float(roc_auc_score(y, probability)),
            'precision': decisions['precision'], 'recall': decisions['recall'],
            'f1': decisions['f1'],
            'brier_score': float(brier_score_loss(y, probability)),
            'threshold': decisions['threshold'],
            'orders': int(len(y)), 'late_rate': float(np.mean(y))}


def run_experiment(items, output_root, source_label):
    """Select model/threshold on validation, then evaluate once on later test orders."""
    orders, population = prepare_orders(items)
    orders, split_summary = chronological_split(orders)
    # Outcome-maturation check: the gap must exceed the observed shipping lag.
    # Shipping lag is used for this audit only, never as a predictor.
    if 'shipping_date_dateorders' in items:
        lag = (pd.to_datetime(items.shipping_date_dateorders) - pd.to_datetime(items.order_date_dateorders)).dt.total_seconds() / 86400
        if lag.max() >= 14:
            raise ValueError('Observed shipping lag reaches the 14-day embargo; review label availability and enlarge the gap.')
    train = orders[orders.split.eq('train')]
    val = orders[orders.split.eq('validation')]
    test = orders[orders.split.eq('test')]
    fit = candidates()
    records = []
    validation_probabilities = {}
    print(f'Training {len(fit)} candidates on {len(train):,} earlier orders...', flush=True)
    for name, model in fit.items():
        model.fit(train[FEATURES], train[TARGET])
        probability = model.predict_proba(val[FEATURES])[:, 1]
        validation_probabilities[name] = probability
        records.append({'model': name, 'split': 'validation', **score(val[TARGET], probability)})
        print(f'Validated {name}', flush=True)
    validation = pd.DataFrame(records)
    # The baseline remains eligible when added model complexity provides no validation gain.
    best = validation.sort_values(['average_precision', 'brier_score'], ascending=[False, True]).iloc[0]['model']
    model = fit[best]
    val_probability = validation_probabilities[best]
    probability_metrics = next(record for record in records if record['model'] == best)
    fixed_metrics = {key: value for key, value in probability_metrics.items() if key not in ('model', 'split')}
    thresholds = pd.DataFrame([
        {**fixed_metrics, **decision_metrics(val[TARGET], val_probability, t)}
        for t in np.arange(0.10, 0.91, 0.05)])
    threshold = float(thresholds.sort_values(['f1', 'threshold'], ascending=[False, False]).iloc[0].threshold)
    # The training-only fitted model stays frozen through final test evaluation.
    probability = model.predict_proba(test[FEATURES])[:, 1]
    metrics = pd.DataFrame([
        {'model': best, 'split': 'test', **score(test[TARGET], probability, threshold)},
        {'model': 'prevalence_baseline', 'split': 'test', **score(test[TARGET], fit['prevalence_baseline'].predict_proba(test[FEATURES])[:, 1], threshold)}])
    run_id = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    out = Path(output_root) / run_id
    out.mkdir(parents=True, exist_ok=False)
    predictions = test[['order_id', 'order_date_dateorders', 'shipping_mode', 'market',
                        'order_region', 'gross_order_sales', TARGET]].copy()
    predictions = predictions.rename(columns={TARGET: 'actual_late'})
    predictions['late_probability'] = probability
    predictions['predicted_late'] = probability >= threshold
    predictions['risk_band'] = pd.cut(probability, [-0.001, 0.33, 0.66, 1.0], labels=['Low', 'Medium', 'High'])
    predictions['prediction_context'] = 'historical_test_set'
    predictions['model_name'] = best
    predictions['model_version'] = run_id
    predictions['decision_threshold'] = threshold
    predictions['training_cutoff'] = train.order_date_dateorders.max()
    predictions['source_label'] = source_label
    population.to_csv(out/'population_audit.csv', index=False)
    split_summary.to_csv(out/'split_summary.csv', index=False)
    validation.to_csv(out/'validation_metrics.csv', index=False)
    thresholds.to_csv(out/'validation_thresholds.csv', index=False)
    metrics.to_csv(out/'test_metrics.csv', index=False)
    predictions.to_csv(out/'historical_test_predictions.csv', index=False)
    risk_groups = summarize_risk_groups(predictions)
    risk_groups.to_csv(out/'risk_group_summary.csv', index=False)
    matrix = pd.DataFrame(confusion_matrix(test[TARGET], probability >= threshold, labels=[0, 1]),
                          index=['actual_not_late', 'actual_late'], columns=['predicted_not_late', 'predicted_late'])
    matrix.to_csv(out/'confusion_matrix.csv')
    fraction, mean = calibration_curve(test[TARGET], probability, n_bins=10, strategy='quantile')
    calibration = pd.DataFrame({'mean_predicted_probability': mean, 'actual_late_rate': fraction})
    calibration.to_csv(out/'calibration.csv', index=False)
    groups = []
    for column in ['shipping_mode', 'order_region']:
        for value, part in predictions.groupby(column, dropna=False):
            y, p = part.actual_late, part.late_probability
            groups.append({'group_field': column, 'group': value, 'orders': len(part),
                'actual_late_rate': y.mean(), 'mean_probability': p.mean(),
                'precision': precision_score(y, p >= threshold, zero_division=0),
                'recall': recall_score(y, p >= threshold, zero_division=0),
                'small_group': len(part) < 100})
    group_metrics = pd.DataFrame(groups)
    group_metrics.to_csv(out/'group_metrics.csv', index=False)
    # Validation importance explains the fixed model without changing its selection.
    sample = val.sample(min(1500, len(val)), random_state=SEED)
    importance = permutation_importance(model, sample[FEATURES], sample[TARGET],
        scoring='average_precision', n_repeats=3, random_state=SEED, n_jobs=1)
    importance = pd.DataFrame({'feature': FEATURES, 'importance_mean': importance.importances_mean,
                               'importance_std': importance.importances_std}).sort_values('importance_mean', ascending=False)
    importance.to_csv(out/'validation_permutation_importance.csv', index=False)
    joblib.dump({'pipeline': model, 'features': FEATURES, 'threshold': threshold,
                 'model_version': run_id}, out/'late_delivery_model.joblib')
    fingerprint = frame_sha256(orders[['order_id', 'order_date_dateorders', *FEATURES, TARGET]])
    manifest = {'run_id': run_id, 'source_label': source_label, 'selected_model': best,
        'feature_allowlist': FEATURES, 'source_order_snapshot_sha256': fingerprint,
        'training_cutoff': str(train.order_date_dateorders.max()), 'gap_days': 14,
        'selection_metric': 'validation average precision; tie-break lower Brier score',
        'threshold_rule': 'maximum validation F1 on predefined 0.10-0.90 grid; not cost-optimal',
        'selected_threshold': threshold, 'test_used_for_tuning': False,
        'python_version': platform.python_version(), 'sklearn_version': sklearn.__version__,
        'population': 'historically non-canceled, non-suspected-fraud orders; eligibility known retrospectively',
        'risk_bands': 'fixed display bins: Low <=0.33; Medium <=0.66; High >0.66, not calibrated intervention policy',
        'limitations': ['Historical proxy late label, not verified customer receipt time.',
            'Retrospective exclusions limit applicability to all orders at placement.',
            'Order-time feature availability is an assumption requiring business confirmation.',
            'Outcome maturity uses shipping timestamp proxy and a 14-day gap.',
            'Predictions describe risk; no causal effect or savings estimate.',
            'Probabilities are not guaranteed calibrated; review reliability plot and Brier score.',
            'Repeated customer IDs may cross time splits, as in returning-customer operations; IDs are not predictors.',
            'Fixed single chronological holdout; rolling backtests remain future work.']}
    (out/'model_manifest.json').write_text(json.dumps(manifest, indent=2), encoding='utf-8')
    print(f'Selected {best}; artifacts saved to {out}', flush=True)
    return {'orders': orders, 'population': population, 'split_summary': split_summary,
        'validation_metrics': validation, 'test_metrics': metrics, 'predictions': predictions,
        'importance': importance, 'calibration': calibration, 'group_metrics': group_metrics,
        'risk_groups': risk_groups,
        'confusion_matrix': matrix, 'manifest': manifest, 'output_dir': out}



def summarize_risk_groups(predictions):
    """Compare probability and observed late rates at the unique-order grain."""
    required = {'order_id', 'late_probability', 'actual_late', 'predicted_late'}
    if required - set(predictions):
        raise ValueError('Required historical prediction fields are missing.')
    if predictions.empty or predictions.order_id.isna().any() or predictions.order_id.duplicated().any():
        raise ValueError('Expected nonempty, unique, nonmissing historical test order IDs.')
    if not predictions.late_probability.between(0, 1).all():
        raise ValueError('Late probabilities must be in [0, 1].')
    if not predictions.actual_late.isin([0, 1]).all():
        raise ValueError('Actual late labels must be binary.')
    if not predictions.predicted_late.isin([True, False, 0, 1]).all():
        raise ValueError('Predicted late decisions must be Boolean or binary.')
    frame = predictions.copy()
    # Recompute from probability, so an old string/category representation cannot alter the rule.
    frame['risk_group'] = pd.cut(frame.late_probability, [-0.001, 0.33, 0.66, 1.0],
                                labels=['Low', 'Medium', 'High'])
    summary = frame.groupby('risk_group', observed=False).agg(
        orders=('order_id', 'size'), mean_late_probability=('late_probability', 'mean'),
        actual_late_orders=('actual_late', 'sum'), actual_late_rate=('actual_late', 'mean'),
        flagged_late_orders=('predicted_late', 'sum')).reset_index()
    summary['share_of_test_orders'] = summary.orders / len(frame)
    summary['probability_rule'] = ['0% to 33% inclusive', 'Above 33% to 66% inclusive', 'Above 66% to 100%']
    summary['prediction_context'] = 'historical_test_set'
    if 'model_version' in frame:
        if frame.model_version.nunique(dropna=False) != 1:
            raise ValueError('Summarize one model run at a time.')
        summary['model_version'] = frame.model_version.iloc[0]
    return summary

def capacity_scenarios(predictions, capacity=100):
    """Compare equal-capacity daily queues using deterministic batch rankings."""
    if not isinstance(capacity, Real) or isinstance(capacity, bool) or not np.isfinite(capacity) or capacity < 1 or int(capacity) != capacity:
        raise ValueError('Daily capacity must be a positive integer.')
    capacity = int(capacity)
    required = {'order_id', 'order_date_dateorders', 'actual_late', 'late_probability'}
    if required - set(predictions):
        raise ValueError('Prediction export is missing required fields.')
    if predictions.empty or predictions.order_id.isna().any() or predictions.order_id.duplicated().any():
        raise ValueError('Expected nonempty, unique, nonmissing test order IDs.')
    df = predictions[['order_id', 'order_date_dateorders', 'actual_late', 'late_probability']].copy()
    df['order_date_dateorders'] = pd.to_datetime(df.order_date_dateorders, errors='raise')
    if df.order_date_dateorders.isna().any():
        raise ValueError('Order dates must be present for daily capacity allocation.')
    for field in ['actual_late', 'late_probability']:
        df[field] = pd.to_numeric(df[field], errors='raise')
    if (not df.actual_late.isin([0, 1]).all() or df.late_probability.isna().any()
            or not df.late_probability.between(0, 1).all()):
        raise ValueError('Actual late labels must be binary and probabilities must be in [0, 1].')
    df['actual_late'] = df.actual_late.astype(int)
    df['day'] = df.order_date_dateorders.dt.date
    base = df.groupby('day').agg(eligible_test_orders=('order_id', 'size'),
                                 actual_late_total=('actual_late', 'sum'))
    policies = []
    for policy, keys, ascending in [
        ('risk_ranked', ['day', 'late_probability', 'order_date_dateorders', 'order_id'], [True, False, True, True]),
        ('arrival_order', ['day', 'order_date_dateorders', 'order_id'], [True, True, True])]:
        selected = df.sort_values(keys, ascending=ascending).groupby('day', sort=False).head(capacity)
        reviewed = selected.groupby('day').agg(reviewed_orders=('order_id', 'size'),
                                               actual_late_in_reviewed=('actual_late', 'sum'))
        policies.append(base.join(reviewed).reset_index().assign(policy=policy, daily_capacity=capacity))
    daily = pd.concat(policies, ignore_index=True).sort_values('day', kind='stable').reset_index(drop=True)
    daily = daily[['day', 'policy', 'eligible_test_orders', 'reviewed_orders',
                   'actual_late_in_reviewed', 'actual_late_total', 'daily_capacity']]
    totals = daily.groupby('policy')[['reviewed_orders', 'actual_late_in_reviewed', 'actual_late_total']].sum()
    totals['review_precision'] = totals.actual_late_in_reviewed / totals.reviewed_orders
    totals['late_capture_rate'] = totals.actual_late_in_reviewed / totals.actual_late_total.replace(0, np.nan)
    return daily, totals.reset_index()
