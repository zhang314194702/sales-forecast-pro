import pandas as pd
import numpy as np
from sklearn.model_selection import train_test_split
from sklearn.metrics import mean_absolute_percentage_error
import warnings
warnings.filterwarnings("ignore")

def add_time_features(df):
    """给DataFrame添加时间特征"""
    df = df.copy()
    df["month_num"] = df["month"].dt.month
    df["quarter"] = df["month"].dt.quarter
    df["is_q4"] = (df["quarter"]==4).astype(int)
    df["is_q1"] = (df["quarter"]==1).astype(int)
    # 月份sin/cos编码（捕捉季节性）
    df["month_sin"] = np.sin(2*np.pi*df["month_num"]/12)
    df["month_cos"] = np.cos(2*np.pi*df["month_num"]/12)
    # 趋势（距离起始月份数）
    df = df.sort_values("month")
    first_month = df["month"].min()
    df["trend"] = (df["month"].dt.year - first_month.year)*12 + (df["month"].dt.month - first_month.month)
    return df

def fit_sku_model(sales_series, factor_df, sku, factor_names, config):
    """
    为单个SKU训练模型：学习因子权重
    返回: weights_dict, model, metrics
    """
    try:
        import xgboost as xgb
        HAS_XGB = True
    except:
        HAS_XGB = False

    # 合并销售数据和因子
    df = factor_df[factor_df["sku"]==sku].copy()
    df = df.sort_values("month").reset_index(drop=True)
    df = add_time_features(df)

    # 对齐销量
    sales_map = dict(zip(sales_series.index, sales_series.values)) if hasattr(sales_series, 'index') else {}
    # sales_series是 Series: index=month, value=sales
    df["sales"] = df["month"].map(sales_series)

    # 去掉NaN（无销量的月份）
    df_model = df[df["sales"].notna()].copy()
    if len(df_model) < 6:
        return None, None, {"mape": np.nan, "n": len(df_model)}

    # 特征：因子 + 时间特征
    feature_cols = [f for f in factor_names if f in df_model.columns]
    time_features = ["month_num","is_q4","is_q1","month_sin","month_cos","trend"]
    for tf in time_features:
        if tf in df_model.columns:
            feature_cols.append(tf)

    X = df_model[feature_cols].fillna(0)
    y = df_model["sales"]

    # 训练/测试分割（按时间顺序，最后3个月做测试）
    split_idx = max(1, len(X)-3)
    X_train, X_test = X.iloc[:split_idx], X.iloc[split_idx:]
    y_train, y_test = y.iloc[:split_idx], y.iloc[split_idx:]

    if HAS_XGB:
        model = xgb.XGBRegressor(
            n_estimators=100, max_depth=3, learning_rate=0.1,
            random_state=42, objective="reg:squarederror"
        )
    else:
        from sklearn.linear_model import Ridge
        model = Ridge(alpha=1.0, random_state=42)

    model.fit(X_train, y_train)

    # 评估
    y_pred = model.predict(X_test)
    y_test_arr = np.array(y_test)
    mask = y_test_arr > 0
    mape = np.mean(np.abs((y_test_arr[mask]-y_pred[mask])/y_test_arr[mask]))*100 if mask.sum()>0 else np.nan

    # 提取因子权重（仅因子列，不含时间特征）
    factor_cols = [f for f in factor_names if f in df_model.columns]
    if HAS_XGB:
        booster = model.get_booster()
        importance = model.feature_importances_
        weights = dict(zip(X.columns, importance))
    else:
        weights = dict(zip(X.columns, model.coef_))

    # 归一化因子权重（只看因子列）
    factor_weights = {f: weights.get(f, 0) for f in factor_cols}
    max_w = max(abs(v) for v in factor_weights.values()) if factor_weights else 1
    if max_w > 0:
        factor_weights = {k: v/max_w for k,v in factor_weights.items()}

    metrics = {"mape": round(mape,2), "n_train": len(X_train), "n_test": len(X_test)}
    return factor_weights, model, metrics

def compute_baseline(sales_series, future_months, forecast_lead=2):
    """
    计算基线预测（简单时间序列：移动平均+趋势）
    """
    s = sales_series.dropna().sort_index()
    if len(s) < 3:
        return [s.mean()]*len(future_months)

    # 趋势：最近6个月的线性回归
    recent = s.iloc[-min(6,len(s)):]
    x = np.arange(len(recent))
    y = recent.values
    if len(x)>1:
        trend = np.polyfit(x, y, 1)[0]
    else:
        trend = 0

    # 季节性：同月份历史均值
    last_val = s.iloc[-1]
    baseline = []
    for i, m in enumerate(future_months):
        mm = m.month
        seasonal_vals = [v for idx,v in s.items() if idx.month==mm and idx!=m]
        seasonal = np.mean(seasonal_vals) if seasonal_vals else last_val
        pred = seasonal + trend*(i+forecast_lead)
        pred = max(pred, 0)
        baseline.append(pred)

    return baseline

def predict_sku(sales_history, factor_df, sku, future_months, factor_names, config):
    """
    对单个SKU做预测
    返回: result_dict
    """
    # 训练模型
    weights, model, metrics = fit_sku_model(sales_history, factor_df, sku, factor_names, config)

    forecast_lead = config.get("forecast_lead", 2)
    alpha = config.get("manual_weight_alpha", 0.5)

    # 基线预测
    baseline = compute_baseline(sales_history, future_months, forecast_lead)

    # 因子调整
    factor_adjustment = []
    factor_detail = []

    for i, m in enumerate(future_months):
        row = factor_df[(factor_df["sku"]==sku)&(factor_df["month"]==m)]
        if row.empty:
            adj = 0
            detail = {}
        else:
            detail = {}
            adj = 0
            for fn in factor_names:
                if fn in row.columns:
                    fval = row.iloc[0][fn]
                    w = weights.get(fn, 0) if weights else 0
                    contrib = w * fval * alpha
                    adj += contrib
                    if abs(fval)>0:
                        detail[fn] = {"val": fval, "weight": w, "contrib": contrib}
            factor_detail.append({"month": m, "detail": detail})
        factor_adjustment.append(adj)

    # 置信区间（简化：±15%）
    conf_low = [max(b*(1-0.15), 0) for b in baseline]
    conf_high = [b*1.15 for b in baseline]

    # 调整后预测
    adjusted = [b*(1+a) for b,a in zip(baseline, factor_adjustment)]
    adjusted = [max(a,0) for a in adjusted]

    return {
        "sku": sku,
        "baseline": baseline,
        "adjusted": adjusted,
        "conf_low": conf_low,
        "conf_high": conf_high,
        "factor_detail": factor_detail,
        "weights": weights,
        "metrics": metrics
    }

def run_forecast(sales_df, factor_df, factor_names, config, future_months, verbose=False):
    """对整个数据集跑预测"""
    results = []
    min_hist = config.get("min_history_months", 12)
    if verbose:
        print(f"[forecast] min_history_months={min_hist}, SKU数={sales_df['sku'].nunique()}")
    skus = sales_df["sku"].unique()

    for sku in skus:
        sku_sales = sales_df[sales_df["sku"]==sku].set_index("month")["sales"].sort_index()
        n = len(sku_sales)
        if n < min_hist:
            if verbose:
                print(f"[forecast] SKU {sku} 历史数据不足: {n}个月 < {min_hist}, 跳过")
            continue

        pred = predict_sku(sku_sales, factor_df, sku, future_months, factor_names, config)
        results.append(pred)

    if verbose:
        print(f"[forecast] 完成: {len(results)} 个SKU预测成功, {len(skus)-len(results)} 个跳过")
    return results
