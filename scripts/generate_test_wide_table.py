"""Generate a synthetic credit-risk application wide table in SQLite.

The generated data is for functional testing only. It contains no real
customer data and deliberately contains application-time features only; the
12-month post-loan outcome is represented solely by the ``Y`` label.

Example:
    conda run -n risk python scripts/generate_test_wide_table.py
    conda run -n risk python scripts/generate_test_wide_table.py \
        --output data/risk_test_wide.db --rows 50000 --seed 20261018 --force
"""

from __future__ import annotations

import argparse
import datetime as dt
import sqlite3
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT = PROJECT_ROOT / "data" / "risk_test_wide.db"
TABLE_NAME = "risk_wide_table"
SCHEMA_VERSION = "1.0"


@dataclass(frozen=True)
class FeatureSpec:
    """One column in the wide table."""

    name: str
    category: str
    dtype: str
    description: str
    direction: str
    is_pboc: bool = False


def _f(
    name: str,
    category: str,
    dtype: str,
    description: str,
    direction: str,
    is_pboc: bool = False,
) -> FeatureSpec:
    """Small constructor to keep the feature catalog readable."""
    return FeatureSpec(name, category, dtype, description, direction, is_pboc)


# Columns that identify or explain the sample rather than serve as risk inputs.
META_SPECS = [
    _f("customer_id", "metadata", "TEXT", "脱敏客户 ID", "neutral"),
    _f("application_id", "metadata", "TEXT", "申请流水号", "neutral"),
    _f("application_date", "metadata", "DATE", "申请日期", "neutral"),
    _f("performance_end_date", "metadata", "DATE", "表现期结束日期", "neutral"),
    _f("vintage_month", "metadata", "TEXT", "申请月份", "neutral"),
    _f("product_type", "metadata", "TEXT", "申请产品", "neutral"),
    _f("channel", "metadata", "TEXT", "申请渠道", "neutral"),
    _f("sample_split", "metadata", "TEXT", "时间切分：train/valid/oot", "neutral"),
    _f("label_matured", "metadata", "INTEGER", "标签是否已成熟", "neutral"),
    _f("sample_weight", "metadata", "REAL", "样本权重，当前为 1", "neutral"),
    _f("Y", "target", "INTEGER", "目标变量：1 为坏客户，0 为好客户", "neutral"),
]


BASIC_FEATURES = [
    _f("age", "basic", "INTEGER", "申请年龄", "neutral"),
    _f("gender_code", "basic", "INTEGER", "性别编码", "neutral"),
    _f("marital_status_code", "basic", "INTEGER", "婚姻状态编码", "neutral"),
    _f("education_level", "basic", "INTEGER", "学历等级，数值越高学历越高", "lower_risk"),
    _f("occupation_type_code", "basic", "INTEGER", "职业类型编码", "neutral"),
    _f("employment_years", "basic", "REAL", "当前单位工作年限", "lower_risk"),
    _f("dependents_count", "basic", "INTEGER", "抚养人数", "higher_risk"),
    _f("residence_city_tier", "basic", "INTEGER", "居住城市等级", "neutral"),
    _f("housing_status_code", "basic", "INTEGER", "住房状态编码", "lower_risk"),
    _f("new_customer_flag", "basic", "INTEGER", "新客户标识", "higher_risk"),
    _f("customer_segment", "basic", "TEXT", "客户分层", "neutral"),
    _f("mobile_tenure_months", "basic", "REAL", "手机号使用月数", "lower_risk"),
]


BANKING_FEATURES = [
    _f("existing_loan_count", "banking", "INTEGER", "存量贷款账户数", "higher_risk"),
    _f("active_loan_count", "banking", "INTEGER", "活跃贷款账户数", "higher_risk"),
    _f("loan_balance", "banking", "REAL", "存量贷款余额", "higher_risk"),
    _f("monthly_installment", "banking", "REAL", "月还款额", "higher_risk"),
    _f("credit_card_count", "banking", "INTEGER", "贷记卡数量", "higher_risk"),
    _f("max_credit_card_limit", "banking", "REAL", "最大贷记卡额度", "neutral"),
    _f("credit_card_utilization", "banking", "REAL", "贷记卡额度使用率", "higher_risk"),
    _f("credit_history_months", "banking", "REAL", "信用历史月数", "lower_risk"),
    _f("recent_loan_inquiry_1m", "banking", "INTEGER", "近 1 个月贷款查询次数", "higher_risk"),
    _f("recent_loan_inquiry_3m", "banking", "INTEGER", "近 3 个月贷款查询次数", "higher_risk"),
    _f("recent_loan_inquiry_6m", "banking", "INTEGER", "近 6 个月贷款查询次数", "higher_risk"),
    _f(
        "recent_credit_card_inquiry_3m",
        "banking",
        "INTEGER",
        "近 3 个月贷记卡查询次数",
        "higher_risk",
    ),
    _f("historical_overdue_count", "banking", "INTEGER", "历史逾期账户数", "higher_risk"),
    _f("historical_max_dpd", "banking", "INTEGER", "历史最大逾期天数", "higher_risk"),
    _f("debt_service_ratio", "banking", "REAL", "月债务支出/月收入", "higher_risk"),
    _f("total_credit_limit", "banking", "REAL", "总授信额度", "neutral"),
    _f("cash_advance_ratio", "banking", "REAL", "现金分期/取现余额占比", "higher_risk"),
    _f("loan_to_income_ratio", "banking", "REAL", "贷款余额/年收入", "higher_risk"),
    _f("requested_amount", "banking", "REAL", "本次申请金额", "higher_risk"),
    _f("loan_term_months", "banking", "INTEGER", "本次申请期限（月）", "neutral"),
]


INCOME_FEATURES = [
    _f("monthly_income", "income", "REAL", "月收入", "lower_risk"),
    _f("annual_income", "income", "REAL", "年收入", "lower_risk"),
    _f("income_stability_score", "income", "REAL", "收入稳定性评分", "lower_risk"),
    _f("income_growth_rate_12m", "income", "REAL", "近 12 个月收入增长率", "lower_risk"),
    _f("disposable_income", "income", "REAL", "可支配收入", "lower_risk"),
    _f("expense_to_income_ratio", "income", "REAL", "月支出/月收入", "higher_risk"),
    _f("salary_day_variance", "income", "REAL", "工资到账日波动天数", "higher_risk"),
    _f("salary_bank_flag", "income", "INTEGER", "工资代发标识", "lower_risk"),
    _f("bonus_ratio", "income", "REAL", "奖金收入占比", "neutral"),
    _f("other_income_ratio", "income", "REAL", "其他收入占比", "higher_risk"),
    _f("cash_flow_volatility", "income", "REAL", "现金流波动率", "higher_risk"),
    _f("avg_account_balance_3m", "income", "REAL", "近 3 个月平均账户余额", "lower_risk"),
    _f("income_missing_flag", "income", "INTEGER", "月收入是否缺失", "higher_risk"),
]


DEVICE_FEATURES = [
    _f("device_age_days", "device", "REAL", "设备使用天数", "lower_risk"),
    _f("device_model_risk_score", "device", "REAL", "设备型号风险分，越高越差", "higher_risk"),
    _f("os_version_risk_score", "device", "REAL", "操作系统版本风险分", "higher_risk"),
    _f("app_version_risk_score", "device", "REAL", "APP 版本风险分", "higher_risk"),
    _f("emulator_flag", "device", "INTEGER", "模拟器标识", "higher_risk"),
    _f("root_jailbreak_flag", "device", "INTEGER", "设备 Root/越狱标识", "higher_risk"),
    _f("sim_age_days", "device", "REAL", "SIM 卡使用天数", "lower_risk"),
    _f("sim_operator_risk_score", "device", "REAL", "SIM 运营商风险分", "higher_risk"),
    _f("device_change_count_30d", "device", "INTEGER", "近 30 天更换设备次数", "higher_risk"),
    _f(
        "device_shared_customers_30d",
        "device",
        "INTEGER",
        "近 30 天同设备关联客户数",
        "higher_risk",
    ),
    _f("ip_risk_score", "device", "REAL", "IP 风险分", "higher_risk"),
    _f("vpn_proxy_flag", "device", "INTEGER", "VPN/代理标识", "higher_risk"),
    _f("location_stability_score", "device", "REAL", "位置稳定性评分", "lower_risk"),
    _f("gps_city_mismatch_flag", "device", "INTEGER", "GPS 城市与申请城市不一致", "higher_risk"),
    _f("night_application_flag", "device", "INTEGER", "夜间申请标识", "higher_risk"),
    _f("screen_resolution_risk_score", "device", "REAL", "屏幕分辨率异常风险分", "higher_risk"),
    _f("device_age_missing_flag", "device", "INTEGER", "设备年龄是否缺失", "higher_risk"),
]


ANTI_FRAUD_FEATURES = [
    _f("fraud_blacklist_flag", "anti_fraud", "INTEGER", "反欺诈黑名单标识", "higher_risk"),
    _f("phone_blacklist_flag", "anti_fraud", "INTEGER", "手机号黑名单标识", "higher_risk"),
    _f("id_verification_flag", "anti_fraud", "INTEGER", "身份证核验通过标识", "lower_risk"),
    _f("face_verify_score", "anti_fraud", "REAL", "人脸核验分数", "lower_risk"),
    _f("emergency_contact_count", "anti_fraud", "INTEGER", "有效紧急联系人数量", "lower_risk"),
    _f("emergency_contact_risk_score", "anti_fraud", "REAL", "紧急联系人关联风险分", "higher_risk"),
    _f("application_velocity_1h", "anti_fraud", "INTEGER", "近 1 小时申请次数", "higher_risk"),
    _f("application_velocity_24h", "anti_fraud", "INTEGER", "近 24 小时申请次数", "higher_risk"),
    _f(
        "same_device_applications_7d", "anti_fraud", "INTEGER", "近 7 天同设备申请数", "higher_risk"
    ),
    _f("same_ip_applications_7d", "anti_fraud", "INTEGER", "近 7 天同 IP 申请数", "higher_risk"),
    _f("address_mismatch_flag", "anti_fraud", "INTEGER", "申请地址不一致标识", "higher_risk"),
    _f("phone_age_days", "anti_fraud", "REAL", "手机号在网天数", "lower_risk"),
    _f("bank_card_verify_flag", "anti_fraud", "INTEGER", "银行卡四要素核验通过标识", "lower_risk"),
    _f("fraud_model_score", "anti_fraud", "REAL", "反欺诈模型风险分，越高越差", "higher_risk"),
    _f("anti_fraud_rule_hits", "anti_fraud", "INTEGER", "反欺诈规则命中数", "higher_risk"),
    _f("agent_suspicious_flag", "anti_fraud", "INTEGER", "代理/中介可疑标识", "higher_risk"),
]


MODEL_FEATURES = [
    _f("pboc_credit_score", "model", "REAL", "人行征信评分，越高越好", "lower_risk", True),
    _f("a_card_score", "model", "REAL", "A 卡申请评分，越高越好", "lower_risk"),
    _f("pboc_score_missing_flag", "model", "INTEGER", "人行征信评分是否缺失", "higher_risk", True),
]


PBOC_FEATURES = [
    _f("pboc_account_count", "pboc", "INTEGER", "人行账户总数", "higher_risk", True),
    _f("pboc_credit_card_count", "pboc", "INTEGER", "人行贷记卡账户数", "higher_risk", True),
    _f("pboc_loan_account_count", "pboc", "INTEGER", "人行贷款账户数", "higher_risk", True),
    _f("pboc_active_account_count", "pboc", "INTEGER", "人行活跃账户数", "higher_risk", True),
    _f("pboc_closed_account_count", "pboc", "INTEGER", "人行已关闭账户数", "neutral", True),
    _f("pboc_credit_history_months", "pboc", "REAL", "人行信用历史月数", "lower_risk", True),
    _f("pboc_total_credit_limit", "pboc", "REAL", "人行授信总额度", "neutral", True),
    _f("pboc_total_balance", "pboc", "REAL", "人行总余额", "higher_risk", True),
    _f("pboc_credit_utilization", "pboc", "REAL", "人行额度使用率", "higher_risk", True),
    _f("pboc_max_credit_card_limit", "pboc", "REAL", "人行最大贷记卡额度", "neutral", True),
    _f("pboc_avg_credit_card_limit", "pboc", "REAL", "人行平均贷记卡额度", "neutral", True),
    _f("pboc_max_loan_amount", "pboc", "REAL", "人行最大贷款金额", "higher_risk", True),
    _f("pboc_total_monthly_payment", "pboc", "REAL", "人行月还款总额", "higher_risk", True),
    _f(
        "pboc_current_overdue_accounts",
        "pboc",
        "INTEGER",
        "人行当前逾期账户数",
        "higher_risk",
        True,
    ),
    _f("pboc_hist_overdue_accounts", "pboc", "INTEGER", "人行历史逾期账户数", "higher_risk", True),
    _f("pboc_30dpd_count_12m", "pboc", "INTEGER", "近 12 个月 30+ 逾期次数", "higher_risk", True),
    _f("pboc_60dpd_count_12m", "pboc", "INTEGER", "近 12 个月 60+ 逾期次数", "higher_risk", True),
    _f("pboc_90dpd_count_12m", "pboc", "INTEGER", "近 12 个月 90+ 逾期次数", "higher_risk", True),
    _f("pboc_overdue_count_12m", "pboc", "INTEGER", "近 12 个月逾期账户数", "higher_risk", True),
    _f("pboc_overdue_count_24m", "pboc", "INTEGER", "近 24 个月逾期账户数", "higher_risk", True),
    _f("pboc_max_dpd_24m", "pboc", "INTEGER", "近 24 个月最大逾期天数", "higher_risk", True),
    _f("pboc_guarantee_count", "pboc", "INTEGER", "人行担保账户数", "higher_risk", True),
    _f("pboc_guarantee_balance", "pboc", "REAL", "人行担保金额", "higher_risk", True),
    _f("pboc_public_record_count", "pboc", "INTEGER", "人行公共记录数", "higher_risk", True),
    _f("pboc_tax_arrears_flag", "pboc", "INTEGER", "欠税记录标识", "higher_risk", True),
    _f("pboc_civil_judgment_flag", "pboc", "INTEGER", "民事判决标识", "higher_risk", True),
    _f("pboc_enforcement_flag", "pboc", "INTEGER", "强制执行标识", "higher_risk", True),
    _f("pboc_bankruptcy_flag", "pboc", "INTEGER", "破产标识", "higher_risk", True),
    _f("pboc_query_count_1m", "pboc", "INTEGER", "人行近 1 个月查询次数", "higher_risk", True),
    _f("pboc_query_count_3m", "pboc", "INTEGER", "人行近 3 个月查询次数", "higher_risk", True),
    _f("pboc_query_count_6m", "pboc", "INTEGER", "人行近 6 个月查询次数", "higher_risk", True),
    _f("pboc_query_count_12m", "pboc", "INTEGER", "人行近 12 个月查询次数", "higher_risk", True),
    _f("pboc_loan_query_3m", "pboc", "INTEGER", "人行近 3 个月贷款审批查询数", "higher_risk", True),
    _f(
        "pboc_credit_card_query_3m",
        "pboc",
        "INTEGER",
        "人行近 3 个月贷记卡审批查询数",
        "higher_risk",
        True,
    ),
    _f(
        "pboc_guarantee_query_6m", "pboc", "INTEGER", "人行近 6 个月担保查询数", "higher_risk", True
    ),
    _f("pboc_new_account_3m", "pboc", "INTEGER", "人行近 3 个月新增账户数", "higher_risk", True),
    _f("pboc_new_loan_6m", "pboc", "INTEGER", "人行近 6 个月新增贷款账户数", "higher_risk", True),
    _f(
        "pboc_new_credit_card_6m",
        "pboc",
        "INTEGER",
        "人行近 6 个月新增贷记卡数",
        "higher_risk",
        True,
    ),
    _f("pboc_revolving_balance_ratio", "pboc", "REAL", "循环贷余额占比", "higher_risk", True),
    _f("pboc_cash_advance_balance_ratio", "pboc", "REAL", "取现余额占比", "higher_risk", True),
    _f("pboc_installment_balance_ratio", "pboc", "REAL", "分期余额占比", "higher_risk", True),
    _f("pboc_secured_loan_ratio", "pboc", "REAL", "有担保贷款余额占比", "lower_risk", True),
    _f("pboc_unsecured_loan_ratio", "pboc", "REAL", "无担保贷款余额占比", "higher_risk", True),
    _f("pboc_consumer_loan_ratio", "pboc", "REAL", "消费贷余额占比", "higher_risk", True),
    _f("pboc_mortgage_ratio", "pboc", "REAL", "房贷余额占比", "lower_risk", True),
    _f("pboc_auto_loan_ratio", "pboc", "REAL", "车贷余额占比", "neutral", True),
    _f("pboc_business_loan_ratio", "pboc", "REAL", "经营贷余额占比", "neutral", True),
    _f("pboc_credit_card_balance_ratio", "pboc", "REAL", "贷记卡余额占比", "higher_risk", True),
    _f("pboc_loan_balance_ratio", "pboc", "REAL", "贷款余额占比", "higher_risk", True),
    _f("pboc_delinquency_amount", "pboc", "REAL", "逾期金额", "higher_risk", True),
    _f("pboc_delinquency_months", "pboc", "INTEGER", "逾期月数", "higher_risk", True),
    _f("pboc_settled_last_6m", "pboc", "INTEGER", "近 6 个月结清账户数", "neutral", True),
    _f("pboc_settled_last_12m", "pboc", "INTEGER", "近 12 个月结清账户数", "neutral", True),
    _f("pboc_special_mention_flag", "pboc", "INTEGER", "人行特别关注标识", "higher_risk", True),
    _f(
        "pboc_five_level_class",
        "pboc",
        "INTEGER",
        "人行五级分类编码，数值越高越差",
        "higher_risk",
        True,
    ),
    _f("pboc_account_age_avg_months", "pboc", "REAL", "人行账户平均账龄", "lower_risk", True),
    _f("pboc_high_utilization_cards", "pboc", "INTEGER", "高使用率贷记卡数量", "higher_risk", True),
    _f("pboc_installment_account_count", "pboc", "INTEGER", "分期账户数量", "higher_risk", True),
    _f("pboc_cash_advance_count_12m", "pboc", "INTEGER", "近 12 个月取现次数", "higher_risk", True),
    _f("pboc_credit_card_active_count", "pboc", "INTEGER", "活跃贷记卡数量", "higher_risk", True),
]


RISK_FEATURES = [
    *BASIC_FEATURES,
    *BANKING_FEATURES,
    *INCOME_FEATURES,
    *DEVICE_FEATURES,
    *ANTI_FRAUD_FEATURES,
    *MODEL_FEATURES,
    *PBOC_FEATURES,
]
ALL_SPECS = [*META_SPECS, *RISK_FEATURES]


def _clip(values: np.ndarray, lower: float, upper: float) -> np.ndarray:
    """Clip an array to a finite interval."""
    return np.clip(values, lower, upper)


def _binary(rng: np.random.Generator, probability: np.ndarray | float, size: int) -> np.ndarray:
    """Draw a 0/1 vector from probabilities."""
    p = np.broadcast_to(np.asarray(probability, dtype=float), (size,))
    return rng.binomial(1, np.clip(p, 0.0, 1.0), size=size).astype(np.int64)


def generate_frame(
    rows: int,
    seed: int,
    bad_rate: float,
) -> tuple[pd.DataFrame, dict[str, object]]:
    """Generate a synthetic application frame with exact bad-rate calibration."""
    if rows < 100:
        raise ValueError("rows must be at least 100.")
    if not 0 < bad_rate < 1:
        raise ValueError("bad_rate must be between 0 and 1.")

    rng = np.random.default_rng(seed)
    n = rows
    risk_z = rng.normal(0, 1, n)
    risk_noise = rng.normal(0, 1, n)
    date_offsets = rng.integers(0, 547, n)
    application_date = pd.Timestamp("2024-01-01") + pd.to_timedelta(date_offsets, unit="D")
    performance_end_date = application_date + pd.DateOffset(years=1)

    # Demographics and application context.
    age = np.clip(np.rint(rng.normal(36, 9, n)), 20, 65).astype(np.int64)
    gender_code = rng.choice([0, 1], n, p=[0.54, 0.46])
    marital_status_code = rng.choice([0, 1, 2], n, p=[0.35, 0.50, 0.15])
    education_level = rng.choice([1, 2, 3, 4, 5], n, p=[0.08, 0.22, 0.42, 0.23, 0.05])
    occupation_type_code = rng.choice([1, 2, 3, 4, 5, 6], n)
    employment_years = np.clip(rng.normal(5, 4, n), 0, 30)
    dependents_count = np.clip(rng.poisson(1, n), 0, 5)
    residence_city_tier = rng.choice([1, 2, 3, 4], n, p=[0.22, 0.35, 0.28, 0.15])
    housing_status_code = rng.choice([1, 2, 3], n, p=[0.55, 0.30, 0.15])
    new_customer_flag = _binary(rng, 0.45 - 0.02 * risk_z, n)
    customer_segment = rng.choice(
        ["mass", "emerging", "affluent", "sme"], n, p=[0.55, 0.25, 0.12, 0.08]
    )
    mobile_tenure_months = np.clip(rng.normal(60, 35, n), 1, 180)

    # Income and affordability. Income is generated before debt ratios.
    monthly_income = np.exp(
        np.clip(
            rng.normal(9.30 - 0.10 * risk_z, 0.45, n),
            np.log(3000),
            np.log(120000),
        )
    )
    monthly_income = np.round(monthly_income, 2)
    annual_income = np.round(monthly_income * 12, 2)
    income_stability_score = np.round(_clip(80 - 8 * risk_z + 8 * risk_noise, 0, 100), 2)
    income_growth_rate_12m = np.round(
        _clip(rng.normal(0.03 - 0.02 * risk_z, 0.10, n), -0.5, 0.5), 4
    )
    expense_to_income_ratio = np.round(
        _clip(0.55 + 0.05 * risk_z + 0.08 * risk_noise, 0.20, 1.20), 4
    )
    disposable_income = np.round(np.maximum(monthly_income * (1 - expense_to_income_ratio), 0), 2)
    salary_day_variance = np.round(_clip(2 + 2 * risk_z + 0.8 * risk_noise, 0, 20), 2)
    salary_bank_flag = _binary(rng, 0.60 - 0.08 * risk_z, n)
    bonus_ratio = np.round(_clip(rng.beta(2, 8, n) + 0.02 * risk_z, 0, 1), 4)
    other_income_ratio = np.round(_clip(rng.beta(1, 8, n) + 0.01 * risk_z, 0, 0.8), 4)
    cash_flow_volatility = np.round(_clip(0.25 + 0.08 * risk_z + 0.08 * risk_noise, 0, 1), 4)
    avg_account_balance_3m = np.round(
        np.exp(np.clip(rng.normal(9.1 - 0.10 * risk_z, 0.7, n), 0, np.log(500000))), 2
    )

    # Banking and borrowing behavior.
    existing_loan_count = np.clip(rng.poisson(np.exp(0.55 + 0.16 * risk_z)), 0, 12).astype(np.int64)
    active_loan_count = np.minimum(
        existing_loan_count, rng.binomial(existing_loan_count, 0.80)
    ).astype(np.int64)
    loan_balance = np.where(
        existing_loan_count > 0,
        existing_loan_count * np.exp(rng.normal(9.9 + 0.10 * risk_z, 0.55, n)),
        0,
    )
    loan_balance = np.round(_clip(loan_balance, 0, 2_000_000), 2)
    monthly_installment = np.round(np.where(existing_loan_count > 0, loan_balance / 36, 0), 2)
    credit_card_count = np.clip(rng.poisson(np.exp(0.30 + 0.12 * risk_z)), 0, 10).astype(np.int64)
    max_credit_card_limit = np.where(
        credit_card_count > 0,
        credit_card_count * np.exp(rng.normal(9.2 + 0.10 * risk_z, 0.35, n)),
        0,
    )
    max_credit_card_limit = np.round(_clip(max_credit_card_limit, 0, 200_000), 2)
    total_credit_limit = np.round(max_credit_card_limit + loan_balance, 2)
    credit_card_utilization = np.round(_clip(0.25 + 0.10 * risk_z + 0.18 * risk_noise, 0, 1.20), 4)
    credit_history_months = np.round(_clip(rng.normal(60 + 10 * risk_z, 40, n), 0, 300), 2)
    inquiry_base = np.maximum(0.10, 0.30 + 0.35 * risk_z)
    recent_loan_inquiry_1m = rng.poisson(inquiry_base).astype(np.int64)
    recent_loan_inquiry_3m = (recent_loan_inquiry_1m + rng.poisson(inquiry_base * 1.5)).astype(
        np.int64
    )
    recent_loan_inquiry_6m = (recent_loan_inquiry_3m + rng.poisson(inquiry_base * 1.8)).astype(
        np.int64
    )
    recent_credit_card_inquiry_3m = rng.poisson(np.maximum(0.10, 0.20 + 0.25 * risk_z)).astype(
        np.int64
    )
    historical_overdue_count = np.clip(
        rng.poisson(np.maximum(0.02, 0.15 + 0.25 * risk_z)), 0, 15
    ).astype(np.int64)
    historical_max_dpd = np.where(
        historical_overdue_count > 0,
        rng.choice([30, 60, 90, 120], n, p=[0.50, 0.28, 0.15, 0.07]),
        0,
    ).astype(np.int64)
    debt_service = monthly_installment + max_credit_card_limit * credit_card_utilization * 0.05
    debt_service_ratio = np.round(_clip(debt_service / np.maximum(monthly_income, 1), 0, 3), 4)
    cash_advance_ratio = np.round(_clip(0.01 + 0.03 * risk_z + 0.02 * risk_noise, 0, 0.5), 4)
    loan_to_income_ratio = np.round(_clip(loan_balance / np.maximum(annual_income, 1), 0, 20), 4)
    requested_amount = np.round(
        np.exp(np.clip(rng.normal(9.8 + 0.10 * risk_z, 0.50, n), np.log(1000), np.log(300000))),
        2,
    )
    loan_term_months = rng.choice([6, 12, 24, 36, 60], n, p=[0.10, 0.35, 0.30, 0.20, 0.05])

    # Device fingerprint and digital risk.
    device_age_days = np.round(_clip(np.exp(rng.normal(5.8 - 0.08 * risk_z, 0.70, n)), 0, 3650), 2)
    device_model_risk_score = np.round(_clip(20 + 6 * risk_z + 8 * risk_noise, 0, 100), 2)
    os_version_risk_score = np.round(_clip(20 + 4 * risk_z + 9 * risk_noise, 0, 100), 2)
    app_version_risk_score = np.round(_clip(20 + 3 * risk_z + 9 * risk_noise, 0, 100), 2)
    emulator_flag = _binary(rng, 0.01 + 0.03 * risk_z, n)
    root_jailbreak_flag = _binary(rng, 0.02 + 0.04 * risk_z, n)
    sim_age_days = np.round(_clip(np.exp(rng.normal(6.3 - 0.05 * risk_z, 0.80, n)), 0, 5000), 2)
    sim_operator_risk_score = np.round(_clip(15 + 5 * risk_z + 8 * risk_noise, 0, 100), 2)
    device_change_count_30d = np.clip(rng.poisson(np.maximum(0, 0.2 + 0.4 * risk_z)), 0, 6).astype(
        np.int64
    )
    device_shared_customers_30d = np.clip(
        rng.poisson(np.maximum(0, 0.1 + 0.3 * risk_z)), 0, 8
    ).astype(np.int64)
    ip_risk_score = np.round(_clip(20 + 10 * risk_z + 15 * risk_noise, 0, 100), 2)
    vpn_proxy_flag = _binary(rng, 0.02 + 0.04 * risk_z, n)
    location_stability_score = np.round(_clip(85 - 5 * risk_z + 7 * risk_noise, 0, 100), 2)
    gps_city_mismatch_flag = _binary(rng, 0.05 + 0.05 * risk_z, n)
    night_application_flag = _binary(rng, 0.18 + 0.06 * risk_z, n)
    screen_resolution_risk_score = np.round(_clip(15 + 5 * risk_z + 8 * risk_noise, 0, 100), 2)

    # Anti-fraud and identity behavior.
    fraud_blacklist_flag = _binary(rng, 0.005 + 0.020 * risk_z, n)
    phone_blacklist_flag = _binary(rng, 0.004 + 0.015 * risk_z, n)
    id_verification_flag = _binary(rng, 0.98 - 0.02 * risk_z, n)
    face_verify_score = np.round(_clip(90 - 6 * risk_z + 8 * risk_noise, 0, 100), 2)
    emergency_contact_count = np.clip(rng.poisson(2.0 + 0.2 * risk_z), 0, 8).astype(np.int64)
    emergency_contact_risk_score = np.round(_clip(15 + 6 * risk_z + 10 * risk_noise, 0, 100), 2)
    application_velocity_1h = np.clip(rng.poisson(np.maximum(0, 0.2 + 0.4 * risk_z)), 0, 10).astype(
        np.int64
    )
    application_velocity_24h = np.clip(
        rng.poisson(np.maximum(0, 0.8 + 1.2 * risk_z)), 0, 30
    ).astype(np.int64)
    same_device_applications_7d = np.clip(
        rng.poisson(np.maximum(0, 0.3 + 0.4 * risk_z)), 0, 30
    ).astype(np.int64)
    same_ip_applications_7d = np.clip(rng.poisson(np.maximum(0, 0.5 + 0.5 * risk_z)), 0, 30).astype(
        np.int64
    )
    address_mismatch_flag = _binary(rng, 0.03 + 0.04 * risk_z, n)
    phone_age_days = np.round(_clip(np.exp(rng.normal(6.7 - 0.05 * risk_z, 0.80, n)), 0, 7000), 2)
    bank_card_verify_flag = _binary(rng, 0.97 - 0.03 * risk_z, n)
    fraud_model_score = np.round(_clip(400 + 120 * risk_z + 100 * risk_noise, 0, 1000), 2)
    anti_fraud_rule_hits = np.clip(rng.poisson(np.maximum(0, 0.10 + 0.20 * risk_z)), 0, 10).astype(
        np.int64
    )
    agent_suspicious_flag = _binary(rng, 0.01 + 0.03 * risk_z, n)

    # Model scores are deliberately correlated with the latent risk factor.
    pboc_credit_score = np.round(_clip(870 - 90 * risk_z + 55 * risk_noise, 300, 1000), 2)
    a_card_score = np.round(_clip(770 - 75 * risk_z + 55 * risk_noise, 300, 850), 2)

    # PBOC/bureau features. Several are projections of the banking behavior
    # above, with additional noise, which keeps them mutually plausible.
    pboc_credit_card_count = np.maximum(
        0, credit_card_count + rng.poisson(np.maximum(0, 0.1 + 0.1 * risk_z))
    ).astype(np.int64)
    pboc_loan_account_count = np.maximum(
        0, existing_loan_count + rng.poisson(np.maximum(0, 0.1 + 0.1 * risk_z))
    ).astype(np.int64)
    pboc_account_count = (pboc_credit_card_count + pboc_loan_account_count).astype(np.int64)
    pboc_closed_account_count = rng.poisson(np.maximum(0.1, 0.6 + 0.1 * risk_z)).astype(np.int64)
    pboc_active_account_count = np.minimum(
        pboc_account_count, active_loan_count + pboc_credit_card_count
    ).astype(np.int64)
    pboc_credit_history_months = np.round(
        _clip(credit_history_months + rng.normal(0, 8, n), 0, 360), 2
    )
    pboc_total_credit_limit = np.round(
        _clip(total_credit_limit + rng.normal(0, 12000, n), 0, 2_500_000), 2
    )
    pboc_total_balance = np.round(
        _clip(
            loan_balance + max_credit_card_limit * credit_card_utilization,
            0,
            2_500_000,
        ),
        2,
    )
    pboc_credit_utilization = np.round(
        _clip(credit_card_utilization + rng.normal(0, 0.03, n), 0, 1.2), 4
    )
    pboc_max_credit_card_limit = np.round(
        _clip(max_credit_card_limit * rng.uniform(0.8, 1.2, n), 0, 250000), 2
    )
    pboc_avg_credit_card_limit = np.round(
        pboc_max_credit_card_limit / np.maximum(pboc_credit_card_count, 1), 2
    )
    pboc_max_loan_amount = np.round(
        _clip(np.maximum(loan_balance, requested_amount), 0, 2_000_000), 2
    )
    pboc_total_monthly_payment = np.round(
        monthly_installment + max_credit_card_limit * credit_card_utilization * 0.05,
        2,
    )
    pboc_current_overdue_accounts = np.clip(
        rng.poisson(np.maximum(0.005, 0.020 + 0.050 * risk_z)), 0, 5
    ).astype(np.int64)
    pboc_hist_overdue_accounts = np.maximum(
        historical_overdue_count,
        rng.poisson(np.maximum(0.01, 0.10 + 0.20 * risk_z)),
    ).astype(np.int64)
    pboc_30dpd_count_12m = np.clip(
        rng.poisson(np.maximum(0.01, 0.05 + 0.12 * risk_z)), 0, 8
    ).astype(np.int64)
    pboc_60dpd_count_12m = np.clip(
        rng.poisson(np.maximum(0.005, 0.02 + 0.07 * risk_z)), 0, 6
    ).astype(np.int64)
    pboc_90dpd_count_12m = np.clip(
        rng.poisson(np.maximum(0.001, 0.005 + 0.030 * risk_z)), 0, 4
    ).astype(np.int64)
    pboc_overdue_count_12m = (
        pboc_30dpd_count_12m + pboc_60dpd_count_12m + pboc_90dpd_count_12m
    ).astype(np.int64)
    pboc_overdue_count_24m = (
        pboc_overdue_count_12m + rng.poisson(np.maximum(0, 0.05 + 0.10 * risk_z))
    ).astype(np.int64)
    pboc_max_dpd_24m = np.maximum(
        historical_max_dpd,
        np.where(pboc_90dpd_count_12m > 0, 90, 0),
    ).astype(np.int64)
    pboc_guarantee_count = np.clip(rng.poisson(np.maximum(0, 0.1 + 0.1 * risk_z)), 0, 8).astype(
        np.int64
    )
    pboc_guarantee_balance = np.round(
        np.maximum(0, pboc_guarantee_count * np.exp(rng.normal(10.2, 0.6, n))), 2
    )
    pboc_public_record_count = np.clip(
        rng.poisson(np.maximum(0.001, 0.02 + 0.03 * risk_z)), 0, 5
    ).astype(np.int64)
    pboc_tax_arrears_flag = _binary(rng, 0.002 + 0.008 * risk_z, n)
    pboc_civil_judgment_flag = _binary(rng, 0.003 + 0.010 * risk_z, n)
    pboc_enforcement_flag = _binary(rng, 0.002 + 0.009 * risk_z, n)
    pboc_bankruptcy_flag = _binary(rng, 0.0005 + 0.002 * risk_z, n)
    pboc_query_count_1m = (recent_loan_inquiry_1m + recent_credit_card_inquiry_3m).astype(np.int64)
    pboc_query_count_3m = (recent_loan_inquiry_3m + recent_credit_card_inquiry_3m).astype(np.int64)
    pboc_query_count_6m = (recent_loan_inquiry_6m + recent_credit_card_inquiry_3m).astype(np.int64)
    pboc_query_count_12m = (
        pboc_query_count_6m + rng.poisson(np.maximum(0, 0.2 + 0.3 * risk_z))
    ).astype(np.int64)
    pboc_loan_query_3m = recent_loan_inquiry_3m.astype(np.int64)
    pboc_credit_card_query_3m = recent_credit_card_inquiry_3m.astype(np.int64)
    pboc_guarantee_query_6m = rng.poisson(np.maximum(0, 0.02 + 0.05 * risk_z)).astype(np.int64)
    pboc_new_account_3m = np.clip(rng.poisson(np.maximum(0, 0.1 + 0.15 * risk_z)), 0, 6).astype(
        np.int64
    )
    pboc_new_loan_6m = np.clip(rng.poisson(np.maximum(0, 0.15 + 0.20 * risk_z)), 0, 8).astype(
        np.int64
    )
    pboc_new_credit_card_6m = np.clip(
        rng.poisson(np.maximum(0, 0.10 + 0.15 * risk_z)), 0, 6
    ).astype(np.int64)
    pboc_revolving_balance_ratio = np.round(
        _clip(0.20 + 0.08 * risk_z + 0.05 * risk_noise, 0, 1), 4
    )
    pboc_cash_advance_balance_ratio = np.round(
        _clip(cash_advance_ratio + rng.normal(0, 0.01, n), 0, 0.6), 4
    )
    pboc_installment_balance_ratio = np.round(
        _clip(0.15 + 0.04 * risk_z + 0.05 * risk_noise, 0, 1), 4
    )
    pboc_secured_loan_ratio = np.round(_clip(0.35 - 0.04 * risk_z + 0.05 * risk_noise, 0, 1), 4)
    pboc_unsecured_loan_ratio = np.round(_clip(0.45 + 0.05 * risk_z + 0.05 * risk_noise, 0, 1), 4)
    pboc_consumer_loan_ratio = np.round(_clip(0.25 + 0.04 * risk_z + 0.05 * risk_noise, 0, 1), 4)
    pboc_mortgage_ratio = np.round(_clip(0.25 - 0.03 * risk_z + 0.04 * risk_noise, 0, 1), 4)
    pboc_auto_loan_ratio = np.round(_clip(0.10 + 0.01 * risk_z + 0.03 * risk_noise, 0, 0.6), 4)
    pboc_business_loan_ratio = np.round(_clip(0.15 + 0.01 * risk_z + 0.04 * risk_noise, 0, 0.8), 4)
    pboc_credit_card_balance_ratio = np.round(
        _clip(credit_card_utilization / np.maximum(credit_card_utilization + 1, 1), 0, 1), 4
    )
    pboc_loan_balance_ratio = np.round(
        _clip(loan_balance / np.maximum(total_credit_limit, 1), 0, 1), 4
    )
    pboc_delinquency_amount = np.round(
        np.where(
            pboc_overdue_count_24m > 0,
            pboc_overdue_count_24m * np.exp(rng.normal(7.5, 0.8, n)),
            0,
        ),
        2,
    )
    pboc_delinquency_months = np.clip(
        rng.poisson(np.maximum(0, 0.05 + 0.10 * risk_z)), 0, 12
    ).astype(np.int64)
    pboc_settled_last_6m = np.clip(rng.poisson(np.maximum(0, 0.1 + 0.1 * risk_z)), 0, 8).astype(
        np.int64
    )
    pboc_settled_last_12m = (
        pboc_settled_last_6m + rng.poisson(np.maximum(0, 0.1 + 0.1 * risk_z))
    ).astype(np.int64)
    pboc_special_mention_flag = _binary(rng, 0.005 + 0.020 * risk_z, n)
    pboc_five_level_class = np.where(
        pboc_special_mention_flag == 1,
        3,
        np.where(pboc_overdue_count_24m > 0, 2, 1),
    ).astype(np.int64)
    pboc_account_age_avg_months = np.round(
        _clip(pboc_credit_history_months / np.maximum(pboc_account_count, 1), 0, 300), 2
    )
    pboc_high_utilization_cards = np.clip(
        np.floor(pboc_credit_card_count * np.clip(pboc_credit_utilization, 0, 1.2)),
        0,
        10,
    ).astype(np.int64)
    pboc_installment_account_count = np.clip(
        pboc_loan_account_count // 2 + rng.poisson(0.2), 0, 8
    ).astype(np.int64)
    pboc_cash_advance_count_12m = np.clip(
        rng.poisson(np.maximum(0, 0.05 + 0.15 * risk_z)), 0, 12
    ).astype(np.int64)
    pboc_credit_card_active_count = np.minimum(
        pboc_credit_card_count, rng.binomial(pboc_credit_card_count, 0.8)
    ).astype(np.int64)

    # Label calibration. This latent risk index is not persisted as a feature.
    risk_index = (
        0.90 * risk_z
        - 0.007 * (pboc_credit_score - 700)
        - 0.005 * (a_card_score - 650)
        + 0.90 * (debt_service_ratio - 0.25)
        + 0.80 * (credit_card_utilization - 0.35)
        + 0.25 * np.log1p(pboc_query_count_3m)
        + 0.50 * np.log1p(historical_overdue_count)
        + 0.60 * historical_max_dpd / 100
        + 0.50 * fraud_blacklist_flag
        + 0.30 * emulator_flag
        + 0.20 * root_jailbreak_flag
        + 0.40 * fraud_model_score / 1000
        - 0.30 * (income_stability_score - 70) / 20
        + 0.25 * night_application_flag
        + 0.20 * address_mismatch_flag
        + 0.15 * cash_flow_volatility
        + 0.15 * loan_to_income_ratio
        + 0.15 * device_model_risk_score / 100
        + 0.40 * risk_noise
    )
    bad_count = int(round(n * bad_rate))
    target = np.zeros(n, dtype=np.int64)
    target[np.argsort(risk_index + rng.normal(0, 0.15, n))[-bad_count:]] = 1

    # Add a small amount of missingness so downstream tests cover NULL handling.
    income_missing = _binary(rng, 0.015, n)
    device_missing = _binary(rng, 0.010, n)
    pboc_missing = _binary(rng, 0.008, n)
    monthly_income = monthly_income.astype(object)
    annual_income = annual_income.astype(object)
    device_age_days = device_age_days.astype(object)
    pboc_credit_score = pboc_credit_score.astype(object)
    monthly_income[income_missing == 1] = None
    annual_income[income_missing == 1] = None
    device_age_days[device_missing == 1] = None
    pboc_credit_score[pboc_missing == 1] = None

    product_type = rng.choice(
        ["cash_loan", "credit_card", "consumer_loan", "auto_loan"],
        n,
        p=[0.35, 0.25, 0.25, 0.15],
    )
    channel = rng.choice(["app", "h5", "branch", "partner"], n, p=[0.55, 0.25, 0.15, 0.05])
    sample_split = np.where(
        application_date <= pd.Timestamp("2024-12-31"),
        "train",
        np.where(application_date <= pd.Timestamp("2025-03-31"), "valid", "oot"),
    )

    columns = {
        "customer_id": [f"CUS{i:09d}" for i in range(1, n + 1)],
        "application_id": [f"APP{i:09d}" for i in range(1, n + 1)],
        "application_date": application_date.strftime("%Y-%m-%d"),
        "performance_end_date": performance_end_date.strftime("%Y-%m-%d"),
        "vintage_month": application_date.strftime("%Y-%m"),
        "product_type": product_type,
        "channel": channel,
        "sample_split": sample_split,
        "label_matured": np.ones(n, dtype=np.int64),
        "sample_weight": np.ones(n, dtype=float),
        "Y": target,
    }
    # The feature list is declared above; this dict makes the output order
    # deterministic and guards against accidental missing columns.
    feature_values = {
        "age": age,
        "gender_code": gender_code,
        "marital_status_code": marital_status_code,
        "education_level": education_level,
        "occupation_type_code": occupation_type_code,
        "employment_years": np.round(employment_years, 2),
        "dependents_count": dependents_count,
        "residence_city_tier": residence_city_tier,
        "housing_status_code": housing_status_code,
        "new_customer_flag": new_customer_flag,
        "customer_segment": customer_segment,
        "mobile_tenure_months": np.round(mobile_tenure_months, 2),
        "existing_loan_count": existing_loan_count,
        "active_loan_count": active_loan_count,
        "loan_balance": loan_balance,
        "monthly_installment": monthly_installment,
        "credit_card_count": credit_card_count,
        "max_credit_card_limit": max_credit_card_limit,
        "credit_card_utilization": credit_card_utilization,
        "credit_history_months": credit_history_months,
        "recent_loan_inquiry_1m": recent_loan_inquiry_1m,
        "recent_loan_inquiry_3m": recent_loan_inquiry_3m,
        "recent_loan_inquiry_6m": recent_loan_inquiry_6m,
        "recent_credit_card_inquiry_3m": recent_credit_card_inquiry_3m,
        "historical_overdue_count": historical_overdue_count,
        "historical_max_dpd": historical_max_dpd,
        "debt_service_ratio": debt_service_ratio,
        "total_credit_limit": total_credit_limit,
        "cash_advance_ratio": cash_advance_ratio,
        "loan_to_income_ratio": loan_to_income_ratio,
        "requested_amount": requested_amount,
        "loan_term_months": loan_term_months,
        "monthly_income": monthly_income,
        "annual_income": annual_income,
        "income_stability_score": income_stability_score,
        "income_growth_rate_12m": income_growth_rate_12m,
        "disposable_income": disposable_income,
        "expense_to_income_ratio": expense_to_income_ratio,
        "salary_day_variance": salary_day_variance,
        "salary_bank_flag": salary_bank_flag,
        "bonus_ratio": bonus_ratio,
        "other_income_ratio": other_income_ratio,
        "cash_flow_volatility": cash_flow_volatility,
        "avg_account_balance_3m": avg_account_balance_3m,
        "income_missing_flag": income_missing,
        "device_age_days": device_age_days,
        "device_model_risk_score": device_model_risk_score,
        "os_version_risk_score": os_version_risk_score,
        "app_version_risk_score": app_version_risk_score,
        "emulator_flag": emulator_flag,
        "root_jailbreak_flag": root_jailbreak_flag,
        "sim_age_days": sim_age_days,
        "sim_operator_risk_score": sim_operator_risk_score,
        "device_change_count_30d": device_change_count_30d,
        "device_shared_customers_30d": device_shared_customers_30d,
        "ip_risk_score": ip_risk_score,
        "vpn_proxy_flag": vpn_proxy_flag,
        "location_stability_score": location_stability_score,
        "gps_city_mismatch_flag": gps_city_mismatch_flag,
        "night_application_flag": night_application_flag,
        "screen_resolution_risk_score": screen_resolution_risk_score,
        "device_age_missing_flag": device_missing,
        "fraud_blacklist_flag": fraud_blacklist_flag,
        "phone_blacklist_flag": phone_blacklist_flag,
        "id_verification_flag": id_verification_flag,
        "face_verify_score": face_verify_score,
        "emergency_contact_count": emergency_contact_count,
        "emergency_contact_risk_score": emergency_contact_risk_score,
        "application_velocity_1h": application_velocity_1h,
        "application_velocity_24h": application_velocity_24h,
        "same_device_applications_7d": same_device_applications_7d,
        "same_ip_applications_7d": same_ip_applications_7d,
        "address_mismatch_flag": address_mismatch_flag,
        "phone_age_days": phone_age_days,
        "bank_card_verify_flag": bank_card_verify_flag,
        "fraud_model_score": fraud_model_score,
        "anti_fraud_rule_hits": anti_fraud_rule_hits,
        "agent_suspicious_flag": agent_suspicious_flag,
        "pboc_credit_score": pboc_credit_score,
        "a_card_score": a_card_score,
        "pboc_score_missing_flag": pboc_missing,
        "pboc_account_count": pboc_account_count,
        "pboc_credit_card_count": pboc_credit_card_count,
        "pboc_loan_account_count": pboc_loan_account_count,
        "pboc_active_account_count": pboc_active_account_count,
        "pboc_closed_account_count": pboc_closed_account_count,
        "pboc_credit_history_months": pboc_credit_history_months,
        "pboc_total_credit_limit": pboc_total_credit_limit,
        "pboc_total_balance": pboc_total_balance,
        "pboc_credit_utilization": pboc_credit_utilization,
        "pboc_max_credit_card_limit": pboc_max_credit_card_limit,
        "pboc_avg_credit_card_limit": pboc_avg_credit_card_limit,
        "pboc_max_loan_amount": pboc_max_loan_amount,
        "pboc_total_monthly_payment": pboc_total_monthly_payment,
        "pboc_current_overdue_accounts": pboc_current_overdue_accounts,
        "pboc_hist_overdue_accounts": pboc_hist_overdue_accounts,
        "pboc_30dpd_count_12m": pboc_30dpd_count_12m,
        "pboc_60dpd_count_12m": pboc_60dpd_count_12m,
        "pboc_90dpd_count_12m": pboc_90dpd_count_12m,
        "pboc_overdue_count_12m": pboc_overdue_count_12m,
        "pboc_overdue_count_24m": pboc_overdue_count_24m,
        "pboc_max_dpd_24m": pboc_max_dpd_24m,
        "pboc_guarantee_count": pboc_guarantee_count,
        "pboc_guarantee_balance": pboc_guarantee_balance,
        "pboc_public_record_count": pboc_public_record_count,
        "pboc_tax_arrears_flag": pboc_tax_arrears_flag,
        "pboc_civil_judgment_flag": pboc_civil_judgment_flag,
        "pboc_enforcement_flag": pboc_enforcement_flag,
        "pboc_bankruptcy_flag": pboc_bankruptcy_flag,
        "pboc_query_count_1m": pboc_query_count_1m,
        "pboc_query_count_3m": pboc_query_count_3m,
        "pboc_query_count_6m": pboc_query_count_6m,
        "pboc_query_count_12m": pboc_query_count_12m,
        "pboc_loan_query_3m": pboc_loan_query_3m,
        "pboc_credit_card_query_3m": pboc_credit_card_query_3m,
        "pboc_guarantee_query_6m": pboc_guarantee_query_6m,
        "pboc_new_account_3m": pboc_new_account_3m,
        "pboc_new_loan_6m": pboc_new_loan_6m,
        "pboc_new_credit_card_6m": pboc_new_credit_card_6m,
        "pboc_revolving_balance_ratio": pboc_revolving_balance_ratio,
        "pboc_cash_advance_balance_ratio": pboc_cash_advance_balance_ratio,
        "pboc_installment_balance_ratio": pboc_installment_balance_ratio,
        "pboc_secured_loan_ratio": pboc_secured_loan_ratio,
        "pboc_unsecured_loan_ratio": pboc_unsecured_loan_ratio,
        "pboc_consumer_loan_ratio": pboc_consumer_loan_ratio,
        "pboc_mortgage_ratio": pboc_mortgage_ratio,
        "pboc_auto_loan_ratio": pboc_auto_loan_ratio,
        "pboc_business_loan_ratio": pboc_business_loan_ratio,
        "pboc_credit_card_balance_ratio": pboc_credit_card_balance_ratio,
        "pboc_loan_balance_ratio": pboc_loan_balance_ratio,
        "pboc_delinquency_amount": pboc_delinquency_amount,
        "pboc_delinquency_months": pboc_delinquency_months,
        "pboc_settled_last_6m": pboc_settled_last_6m,
        "pboc_settled_last_12m": pboc_settled_last_12m,
        "pboc_special_mention_flag": pboc_special_mention_flag,
        "pboc_five_level_class": pboc_five_level_class,
        "pboc_account_age_avg_months": pboc_account_age_avg_months,
        "pboc_high_utilization_cards": pboc_high_utilization_cards,
        "pboc_installment_account_count": pboc_installment_account_count,
        "pboc_cash_advance_count_12m": pboc_cash_advance_count_12m,
        "pboc_credit_card_active_count": pboc_credit_card_active_count,
    }
    columns.update(feature_values)
    expected = {spec.name for spec in ALL_SPECS}
    actual = set(columns)
    missing = expected - actual
    extra = actual - expected
    if missing or extra:
        raise RuntimeError(
            f"Feature catalog mismatch: missing={sorted(missing)}, extra={sorted(extra)}"
        )

    frame = pd.DataFrame(columns, columns=[spec.name for spec in ALL_SPECS])
    frame = frame.sort_values(["application_date", "application_id"]).reset_index(drop=True)
    summary = {
        "rows": n,
        "bad_count": int(target.sum()),
        "bad_rate": float(target.mean()),
        "risk_feature_count": len(RISK_FEATURES),
        "pboc_feature_count": sum(spec.is_pboc for spec in RISK_FEATURES),
        "income_missing_count": int(income_missing.sum()),
        "device_missing_count": int(device_missing.sum()),
        "pboc_missing_count": int(pboc_missing.sum()),
    }
    return frame, summary


def _sql_dtype(dtype: str) -> str:
    """Map catalog dtypes to SQLite affinity."""
    return {
        "TEXT": "TEXT",
        "DATE": "TEXT",
        "INTEGER": "INTEGER",
        "REAL": "REAL",
    }[dtype]


def _create_table(conn: sqlite3.Connection) -> None:
    """Create the wide table with a minimal, query-friendly schema."""
    definitions = []
    for spec in ALL_SPECS:
        sql_type = _sql_dtype(spec.dtype)
        if spec.name == "customer_id":
            definitions.append(f'"{spec.name}" {sql_type} PRIMARY KEY')
        elif spec.name == "application_id":
            definitions.append(f'"{spec.name}" {sql_type} NOT NULL UNIQUE')
        elif spec.name == "Y":
            definitions.append(f'"{spec.name}" {sql_type} NOT NULL CHECK("{spec.name}" IN (0, 1))')
        elif spec.name == "label_matured":
            definitions.append(f'"{spec.name}" {sql_type} NOT NULL')
        else:
            definitions.append(f'"{spec.name}" {sql_type}')
    conn.execute(f'CREATE TABLE "{TABLE_NAME}" ({", ".join(definitions)})')

    dictionary = pd.DataFrame(
        [
            {
                "column_name": spec.name,
                "category": spec.category,
                "dtype": spec.dtype,
                "description": spec.description,
                "direction": spec.direction,
                "is_pboc": int(spec.is_pboc),
                "is_risk_feature": int(spec in RISK_FEATURES),
                "time_semantics": (
                    "application_time" if spec in RISK_FEATURES else "metadata_or_target"
                ),
            }
            for spec in ALL_SPECS
        ]
    )
    dictionary.to_sql("feature_dictionary", conn, if_exists="replace", index=False)
    conn.execute("""
        CREATE TABLE label_definition (
            target_name TEXT PRIMARY KEY,
            bad_value INTEGER NOT NULL,
            good_value INTEGER NOT NULL,
            performance_window_months INTEGER NOT NULL,
            bad_event TEXT NOT NULL,
            label_definition_version TEXT NOT NULL
        )
        """)
    conn.execute(
        """
        INSERT INTO label_definition
            (target_name, bad_value, good_value, performance_window_months, bad_event, label_definition_version)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        ("Y", 1, 0, 12, "贷款后 12 个月内出现逾期 2 期及以上", "synthetic_v1"),
    )


def write_sqlite(
    frame: pd.DataFrame,
    summary: dict[str, object],
    output: Path,
    seed: int,
    force: bool,
) -> None:
    """Write the frame, dictionary, and manifest to a SQLite database."""
    if output.exists() and not force:
        raise FileExistsError(f"{output} already exists; pass --force to replace it.")
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_name(output.name + ".tmp")
    temporary.unlink(missing_ok=True)
    conn = sqlite3.connect(temporary)
    try:
        conn.execute("PRAGMA journal_mode=DELETE")
        conn.execute("PRAGMA synchronous=NORMAL")
        _create_table(conn)
        frame.to_sql(TABLE_NAME, conn, if_exists="append", index=False, chunksize=2000)
        conn.execute(
            f'CREATE INDEX "idx_{TABLE_NAME}_application_date" ON "{TABLE_NAME}" ("application_date")'
        )
        conn.execute(f'CREATE INDEX "idx_{TABLE_NAME}_Y" ON "{TABLE_NAME}" ("Y")')
        conn.execute(f'CREATE INDEX "idx_{TABLE_NAME}_split" ON "{TABLE_NAME}" ("sample_split")')
        manifest = pd.DataFrame(
            [
                {
                    "table_name": TABLE_NAME,
                    "schema_version": SCHEMA_VERSION,
                    "generated_at": dt.datetime.now().isoformat(timespec="seconds"),
                    "seed": seed,
                    **summary,
                }
            ]
        )
        manifest.to_sql("data_manifest", conn, if_exists="replace", index=False)
        conn.commit()
    finally:
        conn.close()
    temporary.replace(output)


def parse_args(argv: Iterable[str] | None = None) -> argparse.Namespace:
    """Parse command-line options."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rows", type=int, default=50_000, help="number of applications")
    parser.add_argument("--bad-rate", type=float, default=0.10, help="target bad-customer rate")
    parser.add_argument("--seed", type=int, default=20261018, help="random seed")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT, help="SQLite output path")
    parser.add_argument("--force", action="store_true", help="replace an existing output file")
    return parser.parse_args(argv)


def main(argv: Iterable[str] | None = None) -> int:
    """Generate and write the synthetic wide table."""
    args = parse_args(argv)
    frame, summary = generate_frame(args.rows, args.seed, args.bad_rate)
    write_sqlite(frame, summary, args.output.resolve(), args.seed, args.force)
    print(f"SQLite written: {args.output.resolve()}")
    print(
        "rows={rows} bad_count={bad_count} bad_rate={bad_rate:.4%} "
        "risk_features={risk_feature_count} pboc_features={pboc_feature_count}".format(**summary)
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
