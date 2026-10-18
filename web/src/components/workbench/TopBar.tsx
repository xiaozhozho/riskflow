import { Database, ShieldCheck } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Separator } from "@/components/ui/separator";
import { formatNumber, formatRate } from "@/lib/format";
import type { PolicyDraft, SampleProfile } from "@/lib/types";

type TopBarProps = {
  draft: PolicyDraft | null;
  profile: SampleProfile | null;
};

export function TopBar({ draft, profile }: TopBarProps) {
  return (
    <header className="app-topbar sticky top-0 z-30 h-[74px] border-b border-white/10 text-white shadow-[0_10px_28px_rgba(8,30,51,0.18)]">
      <div className="mx-auto flex h-full w-full max-w-[1640px] items-center justify-between gap-5 px-5 sm:px-6">
        <div className="flex min-w-0 items-center gap-4">
          <a href="/" className="flex shrink-0 items-center gap-3" aria-label="RiskFlow 首页">
            <span className="grid size-10 place-items-center rounded-xl bg-gradient-to-br from-teal-300 to-sky-700 shadow-[inset_0_0_0_1px_rgba(255,255,255,.22),0_7px_18px_rgba(0,0,0,.18)]">
              <ShieldCheck className="size-5 text-white" strokeWidth={2.1} />
            </span>
            <span className="grid gap-0.5">
              <span className="text-[19px] font-extrabold leading-none tracking-[-0.025em]">
                RiskFlow
              </span>
              <span className="text-[9px] uppercase tracking-[0.14em] text-cyan-100/60">
                Credit policy intelligence
              </span>
            </span>
          </a>
          <Separator orientation="vertical" className="hidden h-7 bg-white/15 sm:block" />
          <div className="hidden min-w-0 items-center gap-2 text-[11px] text-cyan-50/55 sm:flex">
            <span>策略工作台</span>
            <span className="text-cyan-100/25">/</span>
            <span className="truncate font-semibold text-cyan-50/90">
              {draft?.name ?? "策略草稿"}
            </span>
            {draft ? (
              <span className="hidden truncate font-mono text-[9px] text-cyan-100/40 xl:inline">
                {draft.id} · v{draft.version}
              </span>
            ) : null}
          </div>
        </div>

        <div className="flex shrink-0 items-center gap-3">
          <Badge
            variant="outline"
            className="hidden h-7 gap-1.5 rounded-full border-white/10 bg-white/[0.07] px-2.5 text-[10px] text-cyan-50/80 shadow-none md:inline-flex"
          >
            <Database className="size-3 text-teal-200" />
            {profile
              ? `样本 ${formatNumber(profile.rows)} 行 · 坏率 ${formatRate(profile.bad_rate)}`
              : "样本加载中"}
          </Badge>
          <Separator orientation="vertical" className="hidden h-7 bg-white/15 sm:block" />
          <div className="flex items-center gap-2.5">
            <span className="grid size-8 place-items-center rounded-full bg-cyan-100 text-[10px] font-extrabold text-cyan-950">
              SA
            </span>
            <span className="hidden grid-cols-1 gap-0.5 sm:grid">
              <span className="text-[10.5px] font-semibold text-white/90">策略分析师</span>
              <span className="text-[8px] uppercase tracking-[0.08em] text-cyan-100/40">
                Risk strategy
              </span>
            </span>
          </div>
        </div>
      </div>
    </header>
  );
}
