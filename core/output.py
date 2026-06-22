import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils.dataframe import dataframe_to_rows
from datetime import datetime
import os

HEADER_FILL = "FFFF99"   # 黄色表头
SKU_FILL = "E8F0E8"      # SKU分组浅绿
POS_FILL = "C6EFCE"       # 正向因子浅绿
NEG_FILL = "FFC7CE"       # 负向因子浅红
BLUE_FONT = "0000FF"
RED_FONT = "FF0000"
GREEN_FONT = "006100"

def write_sheet(ws, df, header_fill=HEADER_FILL, number_fmt=None):
    """将DataFrame写入worksheet并格式化"""
    rows = dataframe_to_rows(df, index=False, header=True)
    for r_idx, row in enumerate(rows, 1):
        for c_idx, value in enumerate(row, 1):
            cell = ws.cell(row=r_idx, column=c_idx, value=value)
            if r_idx == 1:
                cell.fill = PatternFill("solid", start_color=header_fill)
                cell.font = Font(bold=True, size=10)
                cell.alignment = Alignment(horizontal="center", wrap_text=True)
            else:
                if number_fmt and c_idx > 1:
                    try:
                        cell.number_format = number_fmt
                    except:
                        pass
    # 冻结首行
    ws.freeze_panes = "A2"
    # 自适应列宽
    for col in ws.columns:
        max_len = 0
        col_letter = col[0].column_letter
        for cell in col:
            if cell.value:
                max_len = max(max_len, len(str(cell.value)))
        ws.column_dimensions[col_letter].width = min(max_len+2, 40)

def build_result_sheet(results, future_months, sales_df, sku_name_map=None):
    """构建预测结果Sheet"""
    rows = []
    for pred in results:
        sku = pred["sku"]
        name = sku_name_map.get(sku, sku) if sku_name_map else sku
        for i, month in enumerate(future_months):
            rows.append({
                "SKU": sku,
                "商品名称": name,
                "预测月份": month.strftime("%Y-%m"),
                "基线预测(件)": int(round(pred["baseline"][i])),
                "调整后预测(件)": int(round(pred["adjusted"][i])),
                "置信下限": int(round(pred["conf_low"][i])),
                "置信上限": int(round(pred["conf_high"][i])),
                "异常标注": ""
            })
    return pd.DataFrame(rows)

def build_weights_sheet(results):
    """构建因子权重Sheet"""
    rows = []
    factor_names = []
    for pred in results:
        if pred.get("weights"):
            factor_names = list(pred["weights"].keys())
            break
    if not factor_names:
        return pd.DataFrame()

    for pred in results:
        sku = pred["sku"]
        row = {"SKU": sku}
        for fn in factor_names:
            w = pred.get("weights",{}).get(fn, 0)
            row[fn] = round(w, 4)
        rows.append(row)
    return pd.DataFrame(rows)

def build_eval_sheet(results):
    """构建模型评估Sheet"""
    rows = []
    for pred in results:
        sku = pred["sku"]
        m = pred.get("metrics", {})
        rows.append({
            "SKU": sku,
            "历史拟合MAPE(%)": m.get("mape",""),
            "训练样本数": m.get("n_train",""),
            "测试样本数": m.get("n_test",""),
        })
    return pd.DataFrame(rows)

def write_output(results, future_months, sales_df, explain_df, output_path, sku_name_map=None):
    """写入完整Excel输出文件"""
    wb = Workbook()
    wb.remove(wb.active)

    # Sheet1: 预测结果
    ws1 = wb.create_sheet("预测结果")
    df1 = build_result_sheet(results, future_months, sales_df, sku_name_map)
    write_sheet(ws1, df1)
    # 条件格式：调整后预测>基线 绿色
    green_fill = PatternFill("solid", start_color=POS_FILL)
    red_fill = PatternFill("solid", start_color=NEG_FILL)
    for row in range(2, ws1.max_row+1):
        adj_val = ws1.cell(row=row, column=4).value
        base_val = ws1.cell(row=row, column=3).value
        try:
            adj = float(adj_val) if adj_val is not None else 0.0
            base = float(base_val) if base_val is not None else 0.0
        except (ValueError, TypeError):
            continue
        if adj > base:
            ws1.cell(row=row, column=4).fill = green_fill

    # Sheet2: 因子权重
    df2 = build_weights_sheet(results)
    if not df2.empty:
        ws2 = wb.create_sheet("因子权重")
        write_sheet(ws2, df2, number_fmt="0.0000")

    # Sheet3: 模型评估
    df3 = build_eval_sheet(results)
    ws3 = wb.create_sheet("模型评估")
    write_sheet(ws3, df3, number_fmt="0.00")

    # Sheet4: 预测解释
    if explain_df is not None and not explain_df.empty:
        ws4 = wb.create_sheet("预测解释")
        write_sheet(ws4, explain_df)
        # 预测解释列自动换行
        for row in range(2, ws4.max_row+1):
            cell = ws4.cell(row=row, column=4)
            cell.alignment = Alignment(wrap_text=True, vertical="top")
        ws4.column_dimensions["D"].width = 60

    os.makedirs(os.path.dirname(output_path) if os.path.dirname(output_path) else ".", exist_ok=True)
    wb.save(output_path)
    return output_path
