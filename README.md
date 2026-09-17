# riskflow

riskflow backtests credit-risk strategy rules as a tree and summarizes rule-level and portfolio-level risk impact.

## Business Value

riskflow helps credit strategy teams evaluate interception, lift, and risk segmentation before production rollout.

The project is especially useful for:

- Credit policy backtesting on historical application or behavior data.
- Comparing reject, accept, block, and manual-review branches in a single strategy flow.
- Identifying high-lift rules and cumulative bad-capture contribution.
- Producing visual strategy-tree and line-chart outputs for policy review meetings.
- Supporting iteration before strategy deployment in loan origination, credit card, consumer finance, or anti-fraud decisioning scenarios.

## Project Structure

- `core/metadata.py`: Validates sample keys, normalizes time ordering, merges features point-in-time, records lineage, splits train/valid/oot.
- `core/rule.py`: Defines rule nodes (typed `RuleType`), threshold scanning, rule execution, node statistics, and decision-tree assisted rule discovery.
- `core/strategy.py`: Builds the tree strategy, executes nodes, validates topology, aggregates results, diffs versions, and exports visual/table summaries.
- `core/result.py`: Typed `NodeMetrics`/`PortfolioSummary`, strategy-level, root-sample, rule-node (incl. block) and decisions-based portfolio metrics.
- `core/bad_definition.py`: Configurable DPD/MOB bad definitions with exclusions.
- `core/splits.py`: Time-based train/valid/oot splitting for out-of-time validation.
- `core/univariate.py`: Quantile binning, WOE/IV, KS, PSI single-variable analysis.
- `core/model_metrics.py`: KS/AUC/Gini/PR-AUC/Brier and calibration tables.
- `core/segments.py`: Risk breakdowns by segment dimensions.
- `core/compare.py`: Champion-challenger swap matrix and portfolio deltas.
- `core/profit.py`: Cutoff scan with approval/bad-rate/profit tradeoff.
- `core/registry.py`: File-backed run registry (CSV + JSON) keyed by run id.
- `core/metrics.py` / `core/groups.py`: Shared pure portfolio math (Wilson intervals, decisions attribution).
- `enums.py`: `RuleType` / `ResultKind` / `SplitKind` with string coercion helpers.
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
