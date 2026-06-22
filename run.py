import argparse
import pandas as pd
import numpy as np
import os
import sys
from datetime import datetime, date, timedelta
import calendar

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE_DIR)

from core.parse import parse_sales_file, parse_date
from core.factors import build_factor_df, extend_future_factors, FACTOR_NAMES
from core.model import run_forecast, compute_baseline
from core.explain import build_explanation_df
from core.output import write_output

def load_config(project_name):
    """加载项目配置，支持 .yaml 或 .xlsx（总控表）"""
    # 先找 yaml
    yaml_path = os.path.join(BASE_DIR, "config", "projects", f"{project_name}.yaml")
    xlsx_path = os.path.join(BASE_DIR, "config", "projects", f"{project_name}.xlsx")
    
    # 也支持直接传路径
    if os.path.exists(project_name):
        if project_name.endswith('.xlsx'):
            return load_config_from_excel(project_name)
        elif project_name.endswith('.yaml') or project_name.endswith('.yml'):
            yaml_path = project_name
    
    if os.path.exists(xlsx_path):
        print(f"[配置] 读取Excel总控表: {xlsx_path}")
        return load_config_from_excel(xlsx_path)
    elif os.path.exists(yaml_path):
        import yaml
        with open(yaml_path, "r", encoding="utf-8") as f:
            return yaml.safe_load(f)
    else:
        print(f"[错误] 找不到配置文件: {yaml_path} 或 {xlsx_path}")
        print(f"请先复制模板: cp {os.path.join(BASE_DIR,'config','projects','template.yaml')} {yaml_path}")
        print(f"或创建Excel总控表: {xlsx_path}")
        sys.exit(1)

def load_config_from_excel(excel_path):
    """从Excel总控表读取配置（总控Sheet）"""
    ws = pd.ExcelFile(excel_path)
    if '总控' not in ws.sheet_names:
        print(f"[错误] Excel文件中找不到'总控'Sheet")
        sys.exit(1)
    
    df = pd.read_excel(excel_path, sheet_name='总控', header=None)
    
    config = {
        "project": {"name": "", "forecast_lead": 2},
        "data_source": {},
        "factors": {"auto_predict": []},
        "model": {"min_history_months": 6, "algorithm": "xgboost"},
        "output": {"output_dir": "./output", "output_file": "预测结果_{date}.xlsx"}
    }
    
    # 解析总控表：A列=配置项，B列=值
    for _, row in df.iterrows():
        key = str(row[0]).strip() if pd.notna(row[0]) else ""
        val = row[1] if len(row) > 1 else None
        
        if key == "项目名称":
            config["project"]["name"] = str(val) if pd.notna(val) else ""
        elif key == "预测提前月数":
            try:
                config["project"]["forecast_lead"] = int(float(val))
            except:
                pass
        elif key == "销售数据文件":
            config["data_source"]["file"] = str(val) if pd.notna(val) else ""
        elif key == "Sheet名":
            config["data_source"]["sheet"] = str(val) if pd.notna(val) else ""
        elif key == "SKU列名":
            config["data_source"]["sku_col"] = str(val) if pd.notna(val) else "SKU"
        elif key == "日期列名":
            config["data_source"]["date_col"] = str(val) if pd.notna(val) else "时间"
        elif key == "销量列名":
            config["data_source"]["sales_col"] = str(val) if pd.notna(val) else "成交商品件数"
        elif key == "金额列名":
            if pd.notna(val) and str(val).strip():
                config["data_source"]["amount_col"] = str(val)
        elif key == "最少历史月数":
            try:
                config["model"]["min_history_months"] = int(float(val))
            except:
                pass
        elif key == "算法":
            config["model"]["algorithm"] = str(val) if pd.notna(val) else "xgboost"
        elif key == "预测月数":
            try:
                config["model"]["forecast_months"] = int(float(val))
            except:
                pass
        elif key == "输出目录":
            config["output"]["output_dir"] = str(val) if pd.notna(val) else "./output"
        elif key == "输出文件名":
            config["output"]["output_file"] = str(val) if pd.notna(val) else "预测结果_{date}.xlsx"
        elif key == "自动预判-节假日/大促":
            if str(val).strip() in ("是", "yes", "true", "True"):
                config["factors"]["auto_predict"].append({"name": "节假日/大促", "method": "holiday_calendar"})
        elif key == "自动预判-季节性":
            if str(val).strip() in ("是", "yes", "true", "True"):
                config["factors"]["auto_predict"].append({"name": "季节性", "method": "month_auto"})
    
    # 因子文件 = 本文件
    config["factors"]["file"] = excel_path
    config["factors"]["sheet_per_sku"] = True
    
    print(f"[配置] 项目: {config['project']['name']}")
    print(f"[配置] 销售数据: {config['data_source'].get('file','')}")
    print(f"[配置] 因子文件: {excel_path}（本文件）")
    
    return config

def gen_future_months(n_months, forecast_lead=2, ref_date=None):
    """生成未来N个月的月末日期列表"""
    if ref_date is None:
        ref_date = datetime.now().date()
    # 从 ref_date 往后推 forecast_lead 个月开始
    y, m = ref_date.year, ref_date.month
    # 推进 forecast_lead 个月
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

def build_sku_name_map(sales_df, sku_col="SKU", name_col=None):
    """构建 SKU->商品名称 映射（如果数据里有商品名列）"""
    if name_col and name_col in sales_df.columns:
        mp = sales_df.groupby(sales_df[sku_col].astype(str))[name_col].first().to_dict()
        return mp
    return {}

def main():
    try:
        parser = argparse.ArgumentParser(description="销售预测 Pro")
        parser.add_argument("--project", required=True, help="项目名（对应 config/projects/项目名.yaml）")
        parser.add_argument("--months", type=int, default=3, help="预测未来N个月（默认3）")
        parser.add_argument("--min-history", type=int, default=None, help="最少历史月数（默认读取yaml配置，可用此参数覆盖）")
        parser.add_argument("--sku", default=None, help="只跑指定SKU，多个用逗号分隔，例如：4918116,6088552")
        parser.add_argument("--output", default=None, help="输出文件路径")
        parser.add_argument("--verbose", action="store_true", help="详细日志")
        parser.add_argument("--only-weights", action="store_true", help="只输出因子权重，不预测")
        args = parser.parse_args()

        config = load_config(args.project)
        if args.min_history is not None:
            config["min_history_months"] = args.min_history

        data_cfg = config["data_source"]
        factor_cfg = config.get("factors", {})
        model_cfg = config.get("model", {})
        output_cfg = config.get("output", {})

        # 解析销售数据
        sales_file = data_cfg["file"]
        if not os.path.isabs(sales_file):
            cfg_dir = os.path.join(BASE_DIR, "config", "projects")
            sales_file = os.path.join(cfg_dir, sales_file)

        if args.verbose:
            print(f"[数据] 读取销售文件: {sales_file}")
        sales_df = parse_sales_file(sales_file, data_cfg)
        if args.verbose:
            print(f"[数据] 解析完成: {len(sales_df)} 行, SKU数={sales_df['sku'].nunique()}")

        # 按 --sku 参数过滤
        if args.sku:
            sku_list = [s.strip() for s in args.sku.split(',')]
            sales_df = sales_df[sales_df['sku'].isin(sku_list)].copy()
            if args.verbose:
                print(f"[数据] 过滤后: {len(sales_df)} 行, SKU数={sales_df['sku'].nunique()}")

        sku_name_map = build_sku_name_map(sales_df)

        # 解析因子
        factor_file = factor_cfg.get("file")
        if factor_file and not os.path.isabs(factor_file):
            cfg_dir = os.path.join(BASE_DIR, "config", "projects")
            factor_file = os.path.join(cfg_dir, factor_file)

        factor_df, factor_names = build_factor_df(sales_df, factor_file, factor_cfg, verbose=args.verbose)

        # 生成未来月份
        future_months = gen_future_months(args.months, forecast_lead=config["project"].get("forecast_lead",2))
        if args.verbose:
            print(f"[预测] 预测月份: {[m.strftime('%Y-%m') for m in future_months]}")

        # 扩展未来因子
        factor_df_full = extend_future_factors(factor_df, factor_names, future_months, factor_cfg)

        # 跑预测
        results = run_forecast(sales_df, factor_df_full, factor_names, model_cfg, future_months, verbose=args.verbose)

        # 生成解释
        explain_df = build_explanation_df(results, future_months, sku_name_map)

        # 输出
        if args.output:
            output_path = args.output
        else:
            date_str = datetime.now().strftime("%Y%m%d")
            output_name = output_cfg.get("output_file", "预测结果_{date}.xlsx").replace("{date}", date_str)
            output_dir = output_cfg.get("output_dir", "./output")
            if not os.path.isabs(output_dir):
                output_dir = os.path.join(os.getcwd(), output_dir)
            os.makedirs(output_dir, exist_ok=True)
            output_path = os.path.join(output_dir, output_name)

        write_output(results, future_months, sales_df, explain_df, output_path, sku_name_map)
        print(f"[完成] 预测结果已保存: {output_path}")
        print(f"  SKU数: {len(results)}, 预测月份: {len(future_months)}")
    except Exception as e:
        import traceback
        print(f"[ERROR] {e}")
        traceback.print_exc()
        sys.exit(1)

if __name__ == "__main__":
    main()
