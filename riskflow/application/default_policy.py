"""Seed policy used for the first local workspace."""

from __future__ import annotations

from riskflow.domain.policy import PolicyNodeType, PolicySpec, RuleNode


def default_policy() -> PolicySpec:
    """Return a small, interpretable baseline policy over the test sample."""
    return PolicySpec(
        name="APP_CARD_BASELINE",
        version="3.0.0",
        min_sample=30,
        nodes=[
            RuleNode(
                id="n_blacklist",
                parent_id=None,
                order=10,
                node_type=PolicyNodeType.BLOCK,
                tag="黑名单阻断",
                condition={
                    "field": "fraud_blacklist_flag",
                    "operator": "eq",
                    "value": 1,
                },
                reason_code="R_FRAUD_BLACKLIST",
                owner="反欺诈",
                note="命中反欺诈黑名单时阻断申请。",
            ),
            RuleNode(
                id="n_delinquency",
                parent_id=None,
                order=20,
                node_type=PolicyNodeType.BLOCK,
                tag="历史逾期拦截",
                condition={
                    "field": "pboc_30dpd_count_12m",
                    "operator": "ge",
                    "value": 1,
                },
                reason_code="R_BUREAU_DELINQUENCY",
                owner="策略",
                note="申请前 12 个月存在 30+ 逾期记录。",
            ),
            RuleNode(
                id="n_low_score",
                parent_id=None,
                order=30,
                node_type=PolicyNodeType.BLOCK,
                tag="低征信评分拦截",
                condition={
                    "field": "pboc_credit_score",
                    "operator": "lt",
                    "value": 600,
                },
                reason_code="R_LOW_BUREAU_SCORE",
                owner="策略",
                note="人行征信评分偏低。",
            ),
            RuleNode(
                id="n_high_query",
                parent_id=None,
                order=40,
                node_type=PolicyNodeType.BLOCK,
                tag="高频查询拦截",
                condition={
                    "field": "pboc_query_count_3m",
                    "operator": "gt",
                    "value": 4,
                },
                reason_code="R_HIGH_QUERY",
                owner="策略",
                note="短期贷款审批查询过多，资金需求偏饥渴。",
            ),
            RuleNode(
                id="n_high_utilization",
                parent_id=None,
                order=50,
                node_type=PolicyNodeType.BLOCK,
                tag="高额度使用率拦截",
                condition={
                    "field": "credit_card_utilization",
                    "operator": "gt",
                    "value": 0.95,
                },
                reason_code="R_HIGH_UTILIZATION",
                owner="策略",
                note="贷记卡额度使用率过高。",
            ),
            RuleNode(
                id="n_high_dti",
                parent_id=None,
                order=60,
                node_type=PolicyNodeType.BLOCK,
                tag="高负债收入比阻断",
                condition={
                    "field": "debt_service_ratio",
                    "operator": "gt",
                    "value": 0.45,
                },
                reason_code="R_HIGH_DTI",
                owner="策略",
                note="偿债压力偏高，直接阻断。",
            ),
            RuleNode(
                id="n_stable_income",
                parent_id=None,
                order=70,
                node_type=PolicyNodeType.ACCEPT,
                tag="稳定收入通过",
                condition={
                    "field": "income_stability_score",
                    "operator": "ge",
                    "value": 55,
                },
                reason_code="A_STABLE_INCOME",
                owner="策略",
                note="收入稳定性较好的剩余客户直接通过。",
            ),
        ],
    )
