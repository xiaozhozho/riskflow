import { useEffect, useMemo, useRef, type ReactNode } from "react";
import type { EChartsOption } from "echarts";
import * as echarts from "echarts/core";
import { BarChart, LineChart, PieChart } from "echarts/charts";
import { GridComponent, LegendComponent, TooltipComponent } from "echarts/components";
import { CanvasRenderer } from "echarts/renderers";
import {
  AlertTriangle,
  ArrowUpRight,
  ClipboardCheck,
  FileText,
  Loader2,
  RefreshCw,
  ShieldCheck,
  TrendingDown,
  Users,
} from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { actionBadgeVariant, formatNumber, formatRate } from "@/lib/format";
import { reportUrl } from "@/lib/api";
import type { BacktestResult, BacktestRun, NodeMetric } from "@/lib/types";
import { cn } from "@/lib/utils";

echarts.use([
  BarChart,
  LineChart,
  PieChart,
  GridComponent,
  LegendComponent,
  TooltipComponent,
  CanvasRenderer,
]);

type ResultsDashboardProps = {
  run: BacktestRun | null;
  result: BacktestResult | null;
  busy: string | null;
  onRefresh: () => void;
  onApprove: () => void;
};

export function ResultsDashboard({
  run,
  result,
  busy,
  onRefresh,
  onApprove,
}: ResultsDashboardProps) {
  return (
    <section className="mt-7 space-y-3.5">
      <div className="flex flex-wrap items-end justify-between gap-3 px-1">
        <div>
          <div className="mb-1.5 text-[9px] font-extrabold uppercase tracking-[0.15em] text-primary">
            Backtest evidence
          </div>
          <h2 className="text-xl font-bold tracking-[-0.025em]">回测结果</h2>
          <p className="mt-1 text-[11px] text-muted-foreground">
            以组合指标、节点贡献和稳定性证据支持策略评审。
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {result && run ? (
            <>
              <Button asChild variant="outline" size="sm">
                <a href={reportUrl(run.id)} target="_blank" rel="noreferrer">
                  <FileText />
                  打开报告
                </a>
              </Button>
              <Button variant="outline" size="sm" onClick={onApprove}>
                <ClipboardCheck />
                记录审批
              </Button>
            </>
          ) : null}
          <Button variant="ghost" size="sm" onClick={onRefresh} disabled={!run || !!busy}>
            {busy === "refresh" ? <Loader2 className="animate-spin" /> : <RefreshCw />}
            刷新结果
          </Button>
        </div>
      </div>

      {!result ? <EmptyResults run={run} /> : <ResultContent run={run} result={result} />}
    </section>
  );
}

function EmptyResults({ run }: { run: BacktestRun | null }) {
  return (
    <Card className="border-dashed bg-gradient-to-b from-white to-secondary/30 px-6 py-11 text-center shadow-panel">
      <div className="mx-auto grid max-w-lg place-items-center gap-2">
        <span className="mb-1 grid size-11 place-items-center rounded-full bg-primary/10 text-primary">
          <ArrowUpRight className="size-5" />
        </span>
        <div className="text-[9px] font-extrabold uppercase tracking-[0.16em] text-primary">
          No backtest yet
        </div>
        <h3 className="text-base font-bold">下一步，运行一次可复核的回测</h3>
        <p className="text-[11px] leading-relaxed text-muted-foreground">
          先确认草稿已保存，再选择一个样本切分。完成后，这里会出现组合指标、规则贡献和稳定性图表。
        </p>
        <div className="mt-2 flex flex-wrap justify-center gap-4 text-[10px] text-muted-foreground">
          <span>
            <b className="mr-1 font-mono text-primary">01</b> 保存草稿
          </span>
          <span>
            <b className="mr-1 font-mono text-primary">02</b> 校验规则
          </span>
          <span>
            <b className="mr-1 font-mono text-primary">03</b> 查看证据
          </span>
        </div>
        {run ? (
          <Badge variant="warning" className="mt-2">
            {run.status} · {run.progress}%
          </Badge>
        ) : null}
      </div>
    </Card>
  );
}

function ResultContent({ run, result }: { run: BacktestRun | null; result: BacktestResult }) {
  const summary = result.summary;
  const metrics = [
    {
      label: "样本量",
      value: formatNumber(summary.total),
      detail: `坏样本 ${formatNumber(summary.bad)}`,
      tone: "primary",
      icon: Users,
    },
    {
      label: "基准坏账率",
      value: formatRate(summary.bad_rate),
      detail: "全样本基准",
      tone: "risk",
      icon: AlertTriangle,
    },
    {
      label: "通过率",
      value: formatRate(summary.approval_rate),
      detail: "accept + 默认通过",
      tone: "good",
      icon: ShieldCheck,
    },
    {
      label: "剩余坏账率",
      value: formatRate(summary.remaining_bad_rate),
      detail: `剩余坏样本 ${formatNumber(summary.remaining_bad)}`,
      tone: "risk",
      icon: AlertTriangle,
    },
    {
      label: "坏账捕获率",
      value: formatRate(summary.bad_capture),
      detail: "拒件 + 阻断 + 人工",
      tone: "good",
      icon: TrendingDown,
    },
    {
      label: "拒绝率",
      value: formatRate(summary.reject_rate),
      detail: "拒绝规则",
      tone: "neutral",
      icon: ShieldCheck,
    },
    {
      label: "人工复核率",
      value: formatRate(summary.manual_rate),
      detail: "需要后续复核",
      tone: "warning",
      icon: ClipboardCheck,
    },
    {
      label: "风险下降",
      value: formatRate(summary.risk_reduction),
      detail: "相对基准坏账率",
      tone: "good",
      icon: TrendingDown,
    },
    {
      label: "未知标签",
      value: formatNumber(summary.unknown ?? 0),
      detail: "未成熟或无法判定，已排除",
      tone: "neutral",
      icon: AlertTriangle,
    },
  ] as const;

  const decisionOption = useMemo<EChartsOption>(
    () => ({
      tooltip: { trigger: "item" },
      legend: { bottom: 0, textStyle: { fontSize: 10, color: "#5f7084" } },
      series: [
        {
          type: "pie",
          radius: ["42%", "70%"],
          center: ["50%", "44%"],
          data: result.charts.decisions.map((item) => ({
            name: item.action,
            value: item.count,
          })),
          label: { formatter: "{b}\n{d}%", fontSize: 10, color: "#5f7084" },
          itemStyle: { borderRadius: 5, borderColor: "#fff", borderWidth: 2 },
        },
      ],
      color: ["#0e7c86", "#53b9b4", "#d4a145", "#b84e60", "#8899aa", "#24775b"],
    }),
    [result.charts.decisions],
  );

  const nodeOption = useMemo<EChartsOption>(
    () => ({
      tooltip: { trigger: "axis" },
      grid: { left: 42, right: 18, top: 16, bottom: 60 },
      xAxis: {
        type: "category",
        data: result.charts.nodes.map((item) => item.tag || item.node_id),
        axisLabel: {
          rotate: 24,
          fontSize: 9,
          color: "#5f7084",
          width: 90,
          overflow: "truncate",
        },
      },
      yAxis: {
        type: "value",
        axisLabel: {
          color: "#5f7084",
          formatter: (value: number) => `${(value * 100).toFixed(0)}%`,
        },
        splitLine: { lineStyle: { color: "#edf2f6" } },
      },
      series: [
        {
          type: "bar",
          name: "坏账率",
          data: result.charts.nodes.map((item) => item.risk),
          itemStyle: { color: "#238d99", borderRadius: [4, 4, 0, 0] },
        },
      ],
    }),
    [result.charts.nodes],
  );

  const cumulativeOption = useMemo<EChartsOption>(
    () => ({
      tooltip: { trigger: "axis" },
      grid: { left: 42, right: 18, top: 16, bottom: 55 },
      xAxis: {
        type: "category",
        data: result.charts.cumulative.map((item) => item.tag || item.node_id),
        axisLabel: {
          rotate: 24,
          fontSize: 9,
          color: "#5f7084",
          width: 90,
          overflow: "truncate",
        },
      },
      yAxis: {
        type: "value",
        axisLabel: {
          color: "#5f7084",
          formatter: (value: number) => `${(value * 100).toFixed(0)}%`,
        },
        splitLine: { lineStyle: { color: "#edf2f6" } },
      },
      series: [
        {
          type: "line",
          smooth: true,
          name: "累计坏账捕获",
          data: result.charts.cumulative.map((item) => item.cum_bad_capture),
          areaStyle: { color: "rgba(83,185,180,.16)" },
          lineStyle: { color: "#239da4", width: 2.5 },
          itemStyle: { color: "#239da4" },
        },
      ],
    }),
    [result.charts.cumulative],
  );

  const monthlyOption = useMemo<EChartsOption>(
    () => ({
      tooltip: { trigger: "axis" },
      legend: { top: 0, textStyle: { fontSize: 10, color: "#5f7084" } },
      grid: { left: 42, right: 18, top: 34, bottom: 45 },
      xAxis: {
        type: "category",
        data: result.charts.monthly.map((item) => item.month),
        axisLabel: { color: "#5f7084", fontSize: 9 },
      },
      yAxis: {
        type: "value",
        max: 1,
        axisLabel: {
          color: "#5f7084",
          formatter: (value: number) => `${(value * 100).toFixed(0)}%`,
        },
        splitLine: { lineStyle: { color: "#edf2f6" } },
      },
      series: [
        {
          type: "line",
          name: "通过率",
          smooth: true,
          data: result.charts.monthly.map((item) => item.approval_rate),
          lineStyle: { color: "#24775b" },
        },
        {
          type: "line",
          name: "坏账率",
          smooth: true,
          data: result.charts.monthly.map((item) => item.bad_rate),
          lineStyle: { color: "#b84e60" },
        },
      ],
    }),
    [result.charts.monthly],
  );

  return (
    <Tabs defaultValue="dashboard" className="animate-fade-in">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <TabsList>
          <TabsTrigger value="dashboard">证据看板</TabsTrigger>
          <TabsTrigger value="nodes">节点明细</TabsTrigger>
        </TabsList>
        {run ? (
          <span className="font-mono text-[9px] text-muted-foreground">
            {run.id} · {run.status}
          </span>
        ) : null}
      </div>
      <TabsContent value="dashboard" className="space-y-2.5">
        <div className="grid gap-2.5 sm:grid-cols-2 xl:grid-cols-3">
          {metrics.map((metric, index) => {
            const Icon = metric.icon;
            return (
              <Card
                key={metric.label}
                className={cn(
                  "metric-rail relative overflow-hidden px-3.5 py-3.5",
                  metric.tone,
                  index === metrics.length - 1 && "col-span-2 xl:col-span-1",
                )}
              >
                <div className="flex items-start justify-between gap-2">
                  <div className="text-[9px] font-semibold text-muted-foreground">
                    {metric.label}
                  </div>
                  <Icon className="size-3.5 text-muted-foreground/60" />
                </div>
                <div className="mt-1.5 text-[24px] font-extrabold leading-none tracking-[-0.04em]">
                  {metric.value}
                </div>
                <div className="mt-1.5 truncate text-[9px] text-muted-foreground">
                  {metric.detail}
                </div>
              </Card>
            );
          })}
        </div>
        <div className="grid gap-2.5 lg:grid-cols-2">
          <ChartCard title="决策分布" description="决策流">
            <EChart option={decisionOption} />
          </ChartCard>
          <ChartCard title="节点风险" description="命中与坏账率">
            <EChart option={nodeOption} />
          </ChartCard>
          <ChartCard title="累计坏账捕获" description="规则顺序">
            <EChart option={cumulativeOption} />
          </ChartCard>
          <ChartCard title="月度稳定性" description="通过率与坏账率">
            <EChart option={monthlyOption} />
          </ChartCard>
        </div>
      </TabsContent>
      <TabsContent value="nodes">
        <NodeTable nodes={result.node_metrics} />
      </TabsContent>
    </Tabs>
  );
}

function ChartCard({
  title,
  description,
  children,
}: {
  title: string;
  description: string;
  children: ReactNode;
}) {
  return (
    <Card>
      <CardHeader className="flex-row items-baseline justify-between gap-2 pb-0">
        <CardTitle className="text-xs">{title}</CardTitle>
        <CardDescription>{description}</CardDescription>
      </CardHeader>
      <CardContent className="pt-1">{children}</CardContent>
    </Card>
  );
}

function EChart({ option }: { option: EChartsOption }) {
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!ref.current) return;
    const chart = echarts.init(ref.current);
    chart.setOption(option);
    const onResize = () => chart.resize();
    window.addEventListener("resize", onResize);
    return () => {
      window.removeEventListener("resize", onResize);
      chart.dispose();
    };
  }, [option]);

  return <div ref={ref} className="h-[236px] w-full" />;
}

function NodeTable({ nodes }: { nodes: NodeMetric[] }) {
  return (
    <Card className="overflow-hidden">
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>顺序</TableHead>
            <TableHead>节点</TableHead>
            <TableHead>名称</TableHead>
            <TableHead>动作</TableHead>
            <TableHead>输入样本</TableHead>
            <TableHead>命中样本</TableHead>
            <TableHead>坏账率</TableHead>
            <TableHead>lift</TableHead>
            <TableHead>坏账捕获</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {nodes.map((node) => (
            <TableRow key={node.node_id}>
              <TableCell className="font-mono text-[10px] text-muted-foreground">
                {node.order}
              </TableCell>
              <TableCell className="font-mono text-[10px] text-muted-foreground">
                {node.node_id}
              </TableCell>
              <TableCell className="font-semibold">{node.tag}</TableCell>
              <TableCell>
                <Badge variant={actionBadgeVariant[node.action as keyof typeof actionBadgeVariant]}>
                  {node.action}
                </Badge>
              </TableCell>
              <TableCell>{formatNumber(node.scope_total)}</TableCell>
              <TableCell>{formatNumber(node.matched_total)}</TableCell>
              <TableCell>{formatRate(node.risk)}</TableCell>
              <TableCell className="font-mono">{node.lift.toFixed(2)}</TableCell>
              <TableCell>{formatRate(node.bad_capture)}</TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </Card>
  );
}
