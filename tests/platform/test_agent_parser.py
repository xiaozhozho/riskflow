"""Agent safety and intent parsing tests."""

from riskflow.agent.parser import parse_add_rule, parse_split, parse_update_rule


def test_parse_add_rule_maps_chinese_alias_and_node_type() -> None:
    operation = parse_add_rule(
        "新增规则：贷记卡使用率高于 0.8，拒绝",
        {
            "credit_card_utilization": "REAL",
            "pboc_query_count_3m": "INTEGER",
        },
        [],
    )
    assert operation is not None
    assert operation["op"] == "add_node"
    assert operation["node"]["node_type"] == "block"
    assert operation["node"]["condition"]["field"] == "credit_card_utilization"
    assert operation["node"]["condition"]["operator"] == "gt"
    assert operation["node"]["condition"]["value"] == 0.8


def test_parse_add_rule_supports_two_clauses() -> None:
    operation = parse_add_rule(
        "新增规则：人行征信评分低于 420 且 3 个月查询次数大于 3，拒绝",
        {
            "pboc_credit_score": "REAL",
            "pboc_query_count_3m": "INTEGER",
        },
        [],
    )
    assert operation is not None
    assert [item["field"] for item in operation["node"]["condition"]["all"]] == [
        "pboc_credit_score",
        "pboc_query_count_3m",
    ]


def test_parse_split_defaults_to_all_and_recognizes_oot() -> None:
    assert parse_split("请按 OOT 回测") == "oot"
    assert parse_split("先自动回测") == "all"


def test_parse_update_rule_changes_existing_threshold() -> None:
    operation = parse_update_rule(
        "把低征信评分拦截的阈值调整为 650",
        {"pboc_credit_score": "REAL"},
        [
            {
                "id": "n_low_score",
                "tag": "低征信评分拦截",
                "node_type": "block",
                "condition": {
                    "field": "pboc_credit_score",
                    "operator": "lt",
                    "value": 600,
                },
            }
        ],
    )
    assert operation is not None
    assert operation["op"] == "update_node"
    assert operation["node_id"] == "n_low_score"
    assert operation["node"]["condition"]["value"] == 650
