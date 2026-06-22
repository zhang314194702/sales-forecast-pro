import pandas as pd
import numpy as np
from datetime import datetime, date
import calendar
import json
import os

# 中国法定节假日（2024-2027）
HOLIDAYS_CN = {
    "2024-01": ["2024-01-01"],
    "2024-02": ["2024-02-10","2024-02-11","2024-02-12","2024-02-13","2024-02-14","2024-02-15","2024-02-16","2024-02-17"],
    "2024-04": ["2024-04-04","2024-04-05","2024-04-06"],
    "2024-05": ["2024-05-01","2024-05-02","2024-05-03","2024-05-04","2024-05-05"],
    "2024-06": ["2024-06-10"],
    "2024-09": ["2024-09-15","2024-09-16","2024-09-17"],
    "2024-10": ["2024-10-01","2024-10-02","2024-10-03","2024-10-04","2024-10-05","2024-10-06","2024-10-07"],
    "2025-01": ["2025-01-01"],
    "2025-02": ["2025-02-08","2025-02-09","2025-02-10","2025-02-11","2025-02-12","2025-02-13","2025-02-14","2025-02-15","2025-02-16"],
    "2025-04": ["2025-04-04","2025-04-05","2025-04-06"],
    "2025-05": ["2025-05-01","2025-05-02","2025-05-03","2025-05-04","2025-05-05"],
    "2025-06": ["2025-06-02"],
    "2025-10": ["2025-10-01","2025-10-02","2025-10-03","2025-10-04","2025-10-05","2025-10-06","2025-10-07","2025-10-08"],
    "2026-01": ["2026-01-01","2026-01-02","2026-01-03"],
    "2026-02": ["2026-02-17","2026-02-18","2026-02-19","2026-02-20","2026-02-21","2026-02-22","2026-02-23"],
    "2026-04": ["2026-04-05","2026-04-06","2026-04-07"],
    "2026-05": ["2026-05-01","2026-05-02","2026-05-03","2026-05-04","2026-05-05"],
    "2026-06": ["2026-06-19"],
    "2026-10": ["2026-10-01","2026-10-02","2026-10-03","2026-10-04","2026-10-05","2026-10-06","2026-10-07","2026-10-08"],
}

PROMO_MONTHS = ["06","11"]

FACTOR_NAMES = [
    "促销","定价策略","广告活动","新品发布","产品变更","渠道促销",
    "客户业务计划","客户活动","宏观经济","行业趋势","竞争对手行动",
    "季节性","节假日/大促","地区差异","天气","人工干预",
    "直播/达播","平台销售订单","缺货","投放费用","行业补贴","明星代言"
]


def auto_holiday_factor(month_str):
    """自动预判节假日/大促因子：1=有节假日或大促，0=无"""
    ym = month_str[:7]
    if ym in HOLIDAYS_CN:
        return 1
    mm = month_str[5:7]
    if mm in PROMO_MONTHS:
        return 1
    return 0

def auto_season_factor(month_str, peak_months=[6,7,8]):
    """自动预判季节性因子"""
    mm = int(month_str[5:7])
    return 1 if mm in peak_months else 0


def parse_factor_excel(factor_file, skus=None, verbose=False):
    """
    解析因子Excel文件，返回:
    factors_dict[sku][month_str][factor_name] = val (-1/0/1)
    month_str 格式: '2026-03-01'
    """
    from openpyxl import load_workbook
    import pandas as pd

    wb = load_workbook(factor_file, data_only=True)
    factors_dict = {}
    factor_names = FACTOR_NAMES

    code_to_name = {}
    for i, name in enumerate(factor_names):
        code = chr(ord('a') + i)
        code_to_name[code] = name

    for sheet_name in wb.sheetnames:
        sku_key = str(sheet_name).strip()
        if skus and sku_key not in [str(s) for s in skus]:
            continue

        ws = wb[sheet_name]
        factors_dict[sku_key] = {}

        # 读月份列头（ROW 6，1-indexed；C3=2025-06, D3=2025-07...）
        month_cols = {}
        for col in range(3, min(ws.max_column+1, 20)):
            v = ws.cell(row=6, column=col).value
            if v is None:
                continue
            try:
                dt = pd.Timestamp(v)
                month_str = dt.strftime("%Y-%m-01")
                month_cols[col] = month_str
            except Exception:
                pass

        if verbose:
            print(f"  [{sku_key}] 月份列: {list(month_cols.values())[:3]}...")

        # 读因子行（ROW 7 起，1-indexed；A列=因子代码a-v, B列=因子名）
        for row in range(7, min(ws.max_row+1, 35)):
            code_cell = ws.cell(row=row, column=1).value
            if code_cell is None:
                continue
            code = str(code_cell).strip()
            if code not in code_to_name:
                continue
            factor_name = code_to_name[code]

            for col, ms in month_cols.items():
                v = ws.cell(row=row, column=col).value
                if v is None:
                    val = 0
                else:
                    try:
                        val = int(float(v))
                        if val not in (-1, 0, 1):
                            val = 0
                    except Exception:
                        val = 0

                if ms not in factors_dict[sku_key]:
                    factors_dict[sku_key][ms] = {}
                factors_dict[sku_key][ms][factor_name] = val

    return factors_dict


def build_factor_df(sales_df, factor_file, config, verbose=False):
    """
    构建因子DataFrame，合并销售数据。
    返回: factors_df [sku, month, factor1, factor2,...]
    """
    skus = sales_df["sku"].unique().tolist()
    months = sorted(sales_df["month"].unique())
    factor_names = FACTOR_NAMES.copy()

    rows = []
    for sku in skus:
        for month in months:
            row = {"sku": sku, "month": month}
            for fn in factor_names:
                row[fn] = 0
            rows.append(row)
    df = pd.DataFrame(rows)

    # 从Excel文件读取手动维护的因子
    if factor_file and os.path.exists(factor_file):
        factors_dict = parse_factor_excel(factor_file, skus=skus, verbose=verbose)
        if verbose:
            print(f"[factors] 从 {factor_file} 读取了 {len(factors_dict)} 个SKU的因子数据")

        for sku in skus:
            skey = str(sku)
            if skey not in factors_dict:
                continue
            for month in months:
                mkey = month.strftime("%Y-%m-01")
                if mkey not in factors_dict[skey]:
                    continue
                for fn, val in factors_dict[skey][mkey].items():
                    if fn in df.columns:
                        df.loc[(df["sku"]==skey)&(df["month"]==month), fn] = val

    # 对"节假日/大促"列：Excel里没填的，自动预判
    ht_col = "节假日/大促"
    if ht_col in df.columns:
        mask = df[ht_col] == 0
        df.loc[mask, ht_col] = df.loc[mask, "month"].apply(
            lambda m: auto_holiday_factor(m.strftime("%Y-%m-%d"))
        )

    # 对"季节性"列：自动预判
    sea_col = "季节性"
    peak = config.get("auto_predict", [])
    peak_months = [6,7,8]
    for item in peak:
        if item.get("name") == "季节性":
            peak_months = item.get("params",{}).get("peak_months", [6,7,8])
    if sea_col in df.columns:
        mask = df[sea_col] == 0
        df.loc[mask, sea_col] = df.loc[mask, "month"].apply(
            lambda m: auto_season_factor(m.strftime("%Y-%m-%d"), peak_months)
        )

    return df, factor_names


def extend_future_factors(df, factor_names, future_months, config):
    """为未来月份生成因子（自动预判+手动因子延续）"""
    import pandas as pd

    max_hist_month = df["month"].max()
    future_rows = []

    for sku in df["sku"].unique():
        sku_df = df[df["sku"]==sku].sort_values("month")
        last_row = sku_df.iloc[-1] if len(sku_df) > 0 else None

        for fm in future_months:
            if fm <= max_hist_month:
                continue
            row = {"sku": sku, "month": fm}
            for fn in factor_names:
                # 默认延续最近一个月的因子值
                row[fn] = last_row[fn] if last_row is not None else 0
            future_rows.append(row)

    future_df = pd.DataFrame(future_rows)

    # 自动预判未来月份的节假日/大促、季节性
    for fn in ["节假日/大促", "季节性"]:
        if fn in future_df.columns and fn in factor_names:
            if fn == "节假日/大促":
                future_df[fn] = pd.to_datetime(future_df["month"]).apply(
                    lambda m: auto_holiday_factor(m.strftime("%Y-%m-%d"))
                )
            elif fn == "季节性":
                future_df[fn] = pd.to_datetime(future_df["month"]).apply(
                    lambda m: auto_season_factor(m.strftime("%Y-%m-%d"))
                )

    return pd.concat([df, future_df], ignore_index=True)


def gen_future_months(n_months, forecast_lead=2, ref_date=None):
    """生成未来N个月的月末日期列表"""
    import pandas as pd
    if ref_date is None:
        ref_date = pd.Timestamp.now().date()
    y, m = ref_date.year, ref_date.month
    for _ in range(forecast_lead):
        m += 1
        if m > 12:
            m = 1
            y += 1
    months = []
    for i in range(n_months):
        mm = m + i
        yy = y
        while mm > 12:
            mm -= 12
            yy += 1
        months.append(pd.Timestamp(year=yy, month=mm, day=1))
    return months
