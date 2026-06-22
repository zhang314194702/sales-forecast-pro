import pandas as pd
import numpy as np

FACTOR_DISPLAY = {
    "促销": "促销活动",
    "定价策略": "定价策略调整",
    "广告活动": "广告投放",
    "新品发布": "新品发布",
    "产品变更": "产品变更",
    "渠道促销": "渠道促销",
    "客户业务计划": "客户业务计划",
    "客户活动": "客户活动",
    "宏观经济": "宏观经济",
    "行业趋势": "行业趋势",
    "竞争对手行动": "竞争对手行动",
    "季节性": "季节性因素",
    "节假日/大促": "节假日/大促",
    "地区差异": "地区差异",
    "天气": "天气因素",
    "人工干预": "人工干预",
    "直播/达播": "直播/达播",
    "平台销售订单": "平台销售订单",
    "缺货": "缺货",
    "投放费用": "投放费用",
    "行业补贴": "行业补贴",
    "明星代言": "明星代言",
}

def format_percent(val):
    """格式化百分比"""
    if abs(val)< 0.005:
        return ""
    sign = "+" if val>0 else ""
    return f"{sign}{val*100:.0f}%"

def explain_prediction(pred_result, sku_name_map=None):
    """
    为单个SKU的预测结果生成自然语言解释
    pred_result: predict_sku()的返回值
    """
    sku = pred_result["sku"]
    display_name = sku_name_map.get(sku, sku) if sku_name_map else sku
    explanations = []

    for i, month in enumerate(pred_result.get("_future_months",[])):
        baseline = pred_result["baseline"][i]
        adjusted = pred_result["adjusted"][i]
        detail = pred_result["factor_detail"][i] if i < len(pred_result["factor_detail"]) else {"detail": {}}

        month_str = month.strftime("%Y年%m月")
        change_pct = (adjusted - baseline)/baseline*100 if baseline>0 else 0

        # 主句
        if abs(change_pct) < 3:
            main = f"{month_str}预测{int(adjusted):,}件，与基线基本持平"
        elif change_pct > 0:
            main = f"{month_str}预测{int(adjusted):,}件，较基线(+{change_pct:.0f}%)"
        else:
            main = f"{month_str}预测{int(adjusted):,}件，较基线({change_pct:.0f}%)"

        # 因子贡献
        factors = detail.get("detail", {})
        pos_factors = []
        neg_factors = []
        for fn, info in factors.items():
            contrib = info.get("contrib", 0)
            if contrib > 0.01:
                pos_factors.append((fn, contrib))
            elif contrib < -0.01:
                neg_factors.append((fn, contrib))

        pos_factors.sort(key=lambda x: -x[1])
        neg_factors.sort(key=lambda x: x[1])

        reason_parts = []
        if pos_factors:
            parts = [f"{FACTOR_DISPLAY.get(f,f)}({format_percent(c)})" for f,c in pos_factors[:3]]
            reason_parts.append("主要驱动：" + "、".join(parts))
        if neg_factors:
            parts = [f"{FACTOR_DISPLAY.get(f,f)}({format_percent(c)})" for f,c in neg_factors[:3]]
            reason_parts.append("抵消因子：" + "、".join(parts))

        reason = "；".join(reason_parts) if reason_parts else "无明显驱动因子"
        explanations.append(f"{main}。{reason}。")

    return explanations

def build_explanation_df(results, future_months, sku_name_map=None):
    """构建解释文案DataFrame"""
    rows = []
    for pred in results:
        sku = pred["sku"]
        display = sku_name_map.get(sku, sku) if sku_name_map else sku
        pred["_future_months"] = future_months
        expls = explain_prediction(pred, sku_name_map)
        for i, month in enumerate(future_months):
            rows.append({
                "SKU": sku,
                "商品名称": display,
                "预测月份": month.strftime("%Y-%m"),
                "预测解释": expls[i] if i < len(expls) else ""
            })
    return pd.DataFrame(rows)

def explain_weights(weights):
    """解释因子权重（模型学到了什么）"""
    if not weights:
        return "模型未能学习到有效因子权重（数据量不足）。"
    sorted_w = sorted(weights.items(), key=lambda x: -abs(x[1]))
    top = sorted_w[:5]
    parts = [f"{FACTOR_DISPLAY.get(f,f)}(权重{abs(w):.3f})" for f,w in top if abs(w)>0.01]
    return "主要影响因素：" + "、".join(parts) if parts else "无明显主导因子。"
