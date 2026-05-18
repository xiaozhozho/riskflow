# RiskFlow

RiskFlow is a Python framework for backtesting credit-risk strategy rules as an execution tree, measuring each node's hit rate, bad-capture rate, lift, and remaining portfolio risk. It helps risk strategy analysts validate rejection, manual-review, and acceptance policies before production rollout, with tabular and visual reporting for business review.

## Business Value

RiskFlow is designed for credit risk strategy analysis and development. It turns a rule set into an auditable tree, evaluates rule-by-rule interception impact, and summarizes whether the overall strategy improves risk separation while controlling rejection volume.

The project is especially useful for:

- Credit policy backtesting on historical application or behavior data.
- Comparing reject, accept, block, and manual-review branches in a single strategy flow.
- Identifying high-lift rules and cumulative bad-capture contribution.
- Producing visual strategy-tree and line-chart outputs for policy review meetings.
- Supporting iteration before strategy deployment in loan origination, credit card, consumer finance, or anti-fraud decisioning scenarios.

## Project Structure

- `core/metadata.py`: Normalizes strategy data, handles time sorting, missing-value replacement, and feature joins.
- `core/rule.py`: Defines rule nodes, threshold scanning, rule execution, node statistics, and decision-tree assisted rule discovery.
- `core/strategy.py`: Builds the tree strategy, executes nodes, aggregates results, and exports visual/table summaries.
- `core/result.py`: Computes strategy-level, root-sample, and rule-node performance metrics.
- `viz/charts.py`: Wraps pyecharts components for line, bar, table, map, funnel, and tree visualizations.
- `io/database.py`: Provides MySQL and PostgreSQL helpers for SQL reads, writes, and ORM table creation.
- `utils/`: Shared logging, timing, formatting, merge, and color helpers.

## Environment

The intended interpreter is the Anaconda environment named `risk`:

```bash
conda run -n risk python -m compileall .
```

Install development tools when needed:

```bash
conda run -n risk python -m pip install -e ".[dev]"
```

## Optimization Suggestions

- Replace dynamic `eval` dispatch in `RuleResult.init()` with an explicit method map for safer and easier-to-test result generation.
- Add unit tests for rule execution semantics, especially reject-node subtraction, accept/manual leaf aggregation, empty-node statistics, and metadata merge behavior.
- Add fixture data and example notebooks/scripts so analysts can validate a complete backtest quickly.
- Avoid hard-coded default credentials in `config.py`; keep sample values in `.env.example` and require real credentials through environment variables.
- Add typed return values and validation for public APIs such as `Strategy.create_node()`, `Rule.run()`, and database methods.
- Split visualization generation from metric calculation so batch backtests can run without pyecharts/notebook dependencies.
