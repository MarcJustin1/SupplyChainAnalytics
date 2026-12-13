"""Coherent three-month eligible-order / source-late-label forecasts."""
from pathlib import Path
from datetime import datetime, timezone
from numbers import Real
import json
import warnings

import numpy as np
import pandas as pd
import statsmodels
from scipy.special import expit, logit
from statsmodels.tsa.holtwinters import ExponentialSmoothing
from predictive_modeling import prepare_orders
from provenance import frame_sha256

METHODS = ['last_month', 'trailing_3_month', 'seasonal_naive_12', 'damped_exponential_smoothing']
HORIZON = 3
SEED = 42


def build_monthly_history(items):
    orders, population = prepare_orders(items)
    source_dates = pd.to_datetime(items.order_date_dateorders, errors='raise')
    first_date, last_date = source_dates.min(), source_dates.max()
    start = first_date.to_period('M')
    end = last_date.to_period('M')
    dropped = []
    if first_date.day != 1:
        dropped.append(str(start)); start += 1
    if last_date.day != last_date.days_in_month:
        dropped.append(str(end)); end -= 1
    months = pd.period_range(start, end, freq='M')
    monthly = orders.assign(month=orders.order_date_dateorders.dt.to_period('M')).groupby('month').agg(
        eligible_orders=('order_id', 'size'), late_orders=('late_delivery_risk', 'sum')).reindex(months)
    if monthly.isna().any().any():
        raise ValueError('A calendar month has no eligible observations; review missing coverage rather than filling with zeros.')
    monthly.index = monthly.index.to_timestamp()
    monthly.index.name = 'month'
    monthly['late_rate'] = monthly.late_orders / monthly.eligible_orders
    monthly[['eligible_orders', 'late_orders']] = monthly[['eligible_orders', 'late_orders']].astype(int)
    if len(monthly) < 33:
        raise ValueError('Need at least 33 calendar-complete observed months for the planned backtests and 3-month holdout.')
    if (monthly.late_orders > monthly.eligible_orders).any():
        raise ValueError('Late counts exceed eligible counts.')
    audit = {'first_observed_order': str(first_date), 'last_observed_order': str(last_date),
        'included_first_month': str(monthly.index.min().to_period('M')),
        'included_last_month': str(monthly.index.max().to_period('M')),
        'dropped_edge_months': dropped, 'included_months': len(monthly),
        'completeness_rule': 'Drop edges that do not reach first/last calendar day. Remaining months assumed complete; this does not verify source extraction or late-label maturity.',
        'population': 'Historically non-canceled, non-suspected-fraud orders by ORDER month; not all orders or the month delay was observed.'}
    return monthly, population, audit


def transform(history):
    # Half-count smoothing avoids infinite logits at rates exactly zero or one.
    rate = (history.late_orders + 0.5) / (history.eligible_orders + 1.0)
    return np.column_stack([np.log(history.eligible_orders.to_numpy(dtype=float)), logit(rate)])


def predict_transformed(history, method, horizon=HORIZON):
    if not isinstance(horizon, Real) or isinstance(horizon, bool) or not np.isfinite(horizon) or horizon < 1 or int(horizon) != horizon:
        raise ValueError('Forecast horizon must be a positive integer.')
    horizon = int(horizon)
    z = transform(history)
    if method == 'last_month':
        forecast = np.tile(z[-1], (horizon, 1))
    elif method == 'trailing_3_month':
        forecast = np.tile(z[-3:].mean(axis=0), (horizon, 1))
    elif method == 'seasonal_naive_12':
        if len(history) < 12 or horizon > 12:
            raise ValueError('Seasonal baseline requires 12 months and horizon <=12.')
        forecast = z[-12:][:horizon]
    elif method == 'damped_exponential_smoothing':
        values = []
        for column in range(2):
            with warnings.catch_warnings(record=True) as caught:
                warnings.simplefilter('always')
                fit = ExponentialSmoothing(z[:, column], trend='add', damped_trend=True,
                    seasonal=None, initialization_method='estimated').fit(optimized=True, use_brute=False)
            if any('converg' in str(w.message).lower() for w in caught):
                raise ValueError('Exponential smoothing failed to converge; candidate is not silently accepted.')
            values.append(fit.forecast(horizon))
        forecast = np.column_stack(values)
    else:
        raise ValueError(f'Unknown method {method}')
    if forecast.shape != (horizon, 2) or not np.isfinite(forecast).all():
        raise ValueError('Nonfinite or malformed forecast.')
    return forecast


def inverse(z):
    volume = np.exp(np.clip(z[..., 0], -20, 30))
    rate = expit(z[..., 1])
    return np.stack([volume, volume * rate, rate], axis=-1)


def backtest(history, method, min_train=24, horizon=HORIZON):
    rows = []
    for origin in range(min_train, len(history)-horizon+1):
        train = history.iloc[:origin]
        actual = history.iloc[origin:origin+horizon]
        predicted_z = predict_transformed(train, method, horizon)
        predicted = inverse(predicted_z)
        actual_z = transform(actual)
        for h in range(horizon):
            rows.append({'method': method, 'training_last_month': train.index[-1],
                'forecast_month': actual.index[h], 'horizon': h+1,
                'actual_eligible_orders': int(actual.eligible_orders.iloc[h]),
                'actual_late_orders': int(actual.late_orders.iloc[h]),
                'actual_late_rate': float(actual.late_rate.iloc[h]),
                'predicted_eligible_orders': predicted[h, 0], 'predicted_late_orders': predicted[h, 1],
                'predicted_late_rate': predicted[h, 2],
                'volume_log_error': actual_z[h, 0]-predicted_z[h, 0],
                'rate_logit_error': actual_z[h, 1]-predicted_z[h, 1]})
    return pd.DataFrame(rows)


def evaluate_pairs(pairs):
    values = {}
    for field in ['eligible_orders', 'late_orders', 'late_rate']:
        error = pairs[f'predicted_{field}']-pairs[f'actual_{field}']
        values[field+'_mae'] = float(error.abs().mean())
        values[field+'_rmse'] = float(np.sqrt(np.mean(error**2)))
    values['forecast_records'] = len(pairs)
    return values


def calibrated_forecast(history, method, residuals, draws=2000):
    """Paired horizon-specific empirical error resampling; approximate uncertainty only."""
    rng = np.random.default_rng(SEED)
    base = predict_transformed(history, method)
    months = pd.date_range(history.index[-1]+pd.offsets.MonthBegin(1), periods=HORIZON, freq='MS')
    rows = []
    for h in range(HORIZON):
        errors = residuals.loc[residuals.horizon.eq(h+1), ['volume_log_error', 'rate_logit_error']].to_numpy()
        if len(errors) < 4:
            raise ValueError('Need at least four prior rolling-origin errors per horizon for empirical ranges.')
        sampled = errors[rng.integers(0, len(errors), size=draws)]
        paths = inverse(base[h] + sampled)
        # Late count is derived per simulation, not forecast independently from total count.
        median_volume = float(np.median(paths[:, 0]))
        median_rate = float(np.median(paths[:, 2]))
        row = {'month': months[h], 'horizon': h+1,
            'forecast_eligible_orders': median_volume,
            'forecast_late_rate': median_rate,
            'forecast_late_orders': median_volume*median_rate,
            'calibration_error_pairs': len(errors)}
        quantiles = np.quantile(paths, [0.10, 0.90, 0.025, 0.975], axis=0)
        for j, field in enumerate(['eligible_orders', 'late_orders', 'late_rate']):
            row[field+'_lower80'], row[field+'_upper80'] = quantiles[:2, j]
            row[field+'_lower95'], row[field+'_upper95'] = quantiles[2:, j]
        rows.append(row)
    return pd.DataFrame(rows)


def assess_holdout(records, selected):
    """Flag test underperformance without selecting/tuning another model on test."""
    metrics = pd.DataFrame(records)
    selected_mae = float(metrics.loc[metrics.method.eq(selected), 'late_orders_mae'].iloc[0])
    baseline = metrics.loc[metrics.method.eq('last_month'), 'late_orders_mae']
    if len(baseline) and selected_mae > float(baseline.iloc[0]):
        return {'status': 'holdout_underperformance_demo_only',
            'message': 'Selected method underperformed the last-month baseline on final holdout. Treat future values as educational projections, not an operationally validated forecast. Do not switch methods by tuning on this same test set.',
            'selected_late_order_mae': selected_mae, 'last_month_late_order_mae': float(baseline.iloc[0])}
    return {'status': 'historical_demo_only',
        'message': 'Historical demonstration only: three test months and limited interval calibration do not establish deployment readiness.',
        'selected_late_order_mae': selected_mae}


def plot_forecast(history, forecast, path):
    import matplotlib.pyplot as plt
    fig, axes = plt.subplots(3, 1, figsize=(12, 10), sharex=True)
    for ax, field, title in zip(axes, ['eligible_orders','late_orders','late_rate'],
                               ['Eligible orders', 'Orders with source late label', 'Late-label rate']):
        ax.plot(history.index, history[field], color='#147d92', label='Historical')
        ax.plot(forecast.month, forecast['forecast_'+field], '--o', color='#c06430', label='3-month forecast')
        ax.fill_between(forecast.month, forecast[field+'_lower95'], forecast[field+'_upper95'], color='#c06430', alpha=.10, label='Approx. 95% empirical range')
        ax.fill_between(forecast.month, forecast[field+'_lower80'], forecast[field+'_upper80'], color='#c06430', alpha=.22, label='Approx. 80% empirical range')
        ax.axvline(history.index[-1], color='gray', linestyle=':')
        ax.set_ylabel(title)
        if field=='late_rate': ax.set_ylim(0,1)
    axes[0].legend(loc='upper left', fontsize=8)
    axes[0].set_title('Historical forecast: holdout underperformance - demonstration only' if
        'readiness_status' in forecast and forecast.readiness_status.str.contains('underperformance').any() else
        'Historical portfolio forecast - limited uncertainty calibration')
    axes[-1].set_xlabel('Order month (not current calendar date)')
    fig.autofmt_xdate(); fig.tight_layout(); fig.savefig(path,dpi=150)
    return fig


def run_monthly_forecasting(items, output_root, source_label):
    history, population, coverage = build_monthly_history(items)
    # Final three observed months remain untouched during model/uncertainty selection.
    development = history.iloc[:-HORIZON]
    heldout = history.iloc[-HORIZON:]
    candidates, errors, failed = [], {}, []
    for method in METHODS:
        try:
            pairs = backtest(development, method)
            if pairs.empty: raise ValueError('No rolling-origin forecasts available.')
            candidates.append({'method': method, **evaluate_pairs(pairs)})
            errors[method] = pairs
            print('Backtested:', method, flush=True)
        except (ValueError, RuntimeError, FloatingPointError) as error:
            failed.append({'method': method, 'reason': str(error)})
    if not candidates:
        raise ValueError('No forecasting candidate completed validation.')
    comparison = pd.DataFrame(candidates).sort_values(['late_orders_mae','eligible_orders_mae'])
    selected = str(comparison.iloc[0].method)
    test_records, test_forecasts = [], {}
    for method in dict.fromkeys([selected,'last_month','seasonal_naive_12']):
        if method not in errors: continue
        forecast = calibrated_forecast(development, method, errors[method])
        forecast['method'] = method
        for field in ['eligible_orders','late_orders','late_rate']:
            forecast['actual_'+field] = heldout[field].to_numpy()
            forecast['predicted_'+field] = forecast['forecast_'+field]
        metrics = {'method': method, 'split': 'final_3_month_holdout', **evaluate_pairs(forecast)}
        for field in ['eligible_orders','late_orders','late_rate']:
            metrics[field+'_empirical95_coverage'] = float(((forecast['actual_'+field]>=forecast[field+'_lower95']) &
                (forecast['actual_'+field]<=forecast[field+'_upper95'])).mean())
        test_records.append(metrics)
        test_forecasts[method] = forecast
    # The selected method is fixed; its point component uses all observed complete months.
    # Calibration errors remain from pre-test backtests, not test outcomes.
    future = calibrated_forecast(history, selected, errors[selected])
    run_id = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    out = Path(output_root)/run_id
    out.mkdir(parents=True,exist_ok=False)
    future['method'] = selected
    future['model_version'] = run_id
    future['source_label'] = source_label
    future['training_last_month'] = history.index[-1]
    future['forecast_context'] = 'historical_dataset_cutoff_not_today'
    future['population'] = 'retrospectively eligible non-canceled/non-suspected-fraud orders'
    readiness = assess_holdout(test_records, selected)
    future['readiness_status'] = readiness['status']
    future['readiness_note'] = readiness['message']
    print(readiness['message'], flush=True)
    historical_export = history.reset_index().assign(record_type='historical',source_label=source_label)
    history.to_csv(out/'monthly_history.csv')
    population.to_csv(out/'population_audit.csv',index=False)
    comparison.to_csv(out/'rolling_validation_metrics.csv',index=False)
    pd.concat(errors.values(),ignore_index=True).to_csv(out/'rolling_validation_predictions.csv',index=False)
    pd.DataFrame(failed,columns=['method','reason']).to_csv(out/'failed_candidates.csv',index=False)
    tests = pd.DataFrame(test_records)
    tests.to_csv(out/'final_holdout_metrics.csv',index=False)
    pd.concat(test_forecasts.values(),ignore_index=True).to_csv(out/'final_holdout_predictions.csv',index=False)
    future.to_csv(out/'monthly_late_forecast.csv',index=False)
    # One record per month for convenient Power BI line charts; forecast uncertainty only on forecast rows.
    chart = historical_export.rename(columns={x:'actual_'+x for x in ['eligible_orders','late_orders','late_rate']})
    chart = pd.concat([chart, future.assign(record_type='forecast')],ignore_index=True)
    chart.to_csv(out/'powerbi_monthly_forecast.csv',index=False)
    manifest = {'run_id':run_id,'source_label':source_label,'selected_method':selected,'horizon_months':HORIZON,
        'readiness':readiness,
        'coverage_audit':coverage,'source_monthly_sha256':frame_sha256(history, index=True),
        'model_selection':'lowest rolling-validation late-order MAE; tie-break eligible-order MAE',
        'min_backtest_training_months':24,'final_test_months':[str(x.to_period('M')) for x in heldout.index],
        'test_used_for_model_selection':False,'uncertainty':'paired log-volume/logit-rate errors resampled within horizon; nominal 80/95% empirical ranges, not guaranteed coverage',
        'point_forecast':'median empirical eligible-volume and rate, late count derived as their product',
        'calibration_origin_count':int(errors[selected].training_last_month.nunique()),
        'seed':SEED,'statsmodels_version':statsmodels.__version__,
        'limitations':['Only about three years of monthly history; few rolling-origin errors per horizon.',
            'Overlapping rolling forecasts are correlated; uncertainty is approximate and may miss structural breaks.',
            'Three held-out months cannot establish reliable coverage or long-run accuracy.',
            'Calendar-edge completeness is a documented assumption, not proof of extract completeness.',
            'Source labels are used retrospectively; label availability/maturity at each historical origin is not verified.',
            'Retrospective cancellation/fraud exclusions restrict the forecast population.',
            'No future order details, causal intervention effects, or forecasts of exact delay days.',
            'No carrier costs, stock levels or capacity data available; no savings/optimization claim.']}
    (out/'forecast_manifest.json').write_text(json.dumps(manifest,indent=2),encoding='utf-8')
    plot_forecast(history,future,out/'monthly_forecast.png')
    print(f'Selected {selected}; forecast {future.month.min():%Y-%m} to {future.month.max():%Y-%m}',flush=True)
    return {'history':history,'population':population,'coverage':coverage,'validation':comparison,
        'test_metrics':tests,'test_predictions':test_forecasts[selected],
        'future':future,'readiness':readiness,'manifest':manifest,'output_dir':out,'failed_candidates':failed}
