import pandas as pd
import numpy as np
from openpyxl import load_workbook
from datetime import datetime
import calendar
import re
import json

def parse_date(val):
    """统一日期格式为 YYYY-MM-01"""
    if pd.isna(val):
        return None
    # 处理整数格式：202312 -> 2023-12-01
    if isinstance(val, (int, np.integer)):
        s = str(val)
        if len(s) >= 6:
            y = s[:4]
            m = s[4:6]
            return f"{y}-{m}-01"
    if isinstance(val, (datetime, pd.Timestamp)):
        return f"{val.year}-{val.month:02d}-01"
    s = str(val).strip()
    # YYYYMM 格式
    if len(s) >= 6 and s[:6].isdigit():
        y = s[:4]
        m = s[4:6]
        return f"{y}-{m}-01"
    # YYYY-MM 格式
    m = re.match(r'^(\d{4})-(\d{1,2})', s)
    if m:
        return f"{m.group(1)}-{int(m.group(2)):02d}-01"
    return None

def fuzzy_find_col(df, candidates):
    """
    在 df.columns 中模糊查找列名。
    candidates: list，优先精确匹配，再模糊包含匹配。
    返回匹配到的真实列名，找不到则返回 None。
    """
    # 1. 精确匹配
    for c in df.columns:
        if str(c).strip() == str(candidates[0]).strip():
            return c
    # 2. 精确匹配所有候选
    for cand in candidates:
        for c in df.columns:
            if str(c).strip() == str(cand).strip():
                return c
    # 3. 模糊包含匹配（候选词在列名中）
    for cand in candidates:
        cand_lower = str(cand).lower().strip()
        for c in df.columns:
            if cand_lower and cand_lower in str(c).lower():
                return c
    return None

def parse_sales_file(file_path, config):
    """
    解析销售数据Excel，输出标准化月度数据。
    返回 DataFrame: [sku, month, sales, amount(可选)]
    """
    sheet = config.get("sheet")
    sku_hint = config.get("sku_col", "SKU")
    date_hint = config.get("date_col", "时间")
    sales_hint = config.get("sales_col", "成交商品件数")
    amount_hint = config.get("amount_col")

    # 读取Excel
    if sheet:
        df = pd.read_excel(file_path, sheet_name=sheet)
    else:
        df = pd.read_excel(file_path, sheet_name=0)

    print(f"[parse] 文件列名: {df.columns.tolist()[:10]}")

    # 查找真实列名
    sku_col = fuzzy_find_col(df, [sku_hint, "SKU", "sku", "item_sku_id"])
    date_col = fuzzy_find_col(df, [date_hint, "时间", "日期", "成交月", "month", "date"])
    sales_col = fuzzy_find_col(df, [sales_hint, "成交商品件数", "销量", "sales", "件数", "成交数量"])
    amount_col = fuzzy_find_col(df, [amount_hint, "成交金额", "amount", "GMV"]) if amount_hint else None

    print(f"[parse] 匹配列: sku={sku_col}, date={date_col}, sales={sales_col}, amount={amount_col}")

    if sku_col is None or date_col is None or sales_col is None:
        raise ValueError(f"无法识别必要列: sku={sku_col}, date={date_col}, sales={sales_col}")

    # 解析日期
    df["_month"] = df[date_col].apply(parse_date)
    before = len(df)
    df = df[df["_month"].notna()].copy()
    print(f"[parse] 日期解析: {before} -> {len(df)} 行有效")

    # 确保销量为数值
    df[sales_col] = pd.to_numeric(df[sales_col], errors="coerce")
    if amount_col:
        df[amount_col] = pd.to_numeric(df[amount_col], errors="coerce")

    # 按月+SKU聚合
    group_keys = [df[sku_col].astype(str), df["_month"]]
    agg_dict = {sales_col: "sum"}
    if amount_col:
        agg_dict[amount_col] = "sum"

    result = df.groupby(group_keys).agg(agg_dict).reset_index()
    print(f"[parse] 聚合后: {len(result)} 行")

    # 重命名列为标准名
    col_map = {sku_col: "sku", "_month": "month", sales_col: "sales"}
    if amount_col:
        col_map[amount_col] = "amount"
    result = result.rename(columns=col_map)

    # 只保留标准列
    keep_cols = ["sku", "month", "sales"]
    if amount_col:
        keep_cols.append("amount")
    result = result[keep_cols].copy()
    result["month"] = pd.to_datetime(result["month"])

    print(f"[parse] 完成: {result.shape}, SKU数={result['sku'].nunique()}, 销量>0的行={ (result['sales']>0).sum() }")

    return result.sort_values(["sku", "month"]).reset_index(drop=True)
