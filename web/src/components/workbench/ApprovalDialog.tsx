import { useEffect, useState } from "react";
import { ClipboardCheck, Loader2 } from "lucide-react";

import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";

type ApprovalDialogProps = {
  open: boolean;
  busy: string | null;
  onOpenChange: (open: boolean) => void;
  onSubmit: (reviewer: string, comment: string) => Promise<void>;
};

export function ApprovalDialog({ open, busy, onOpenChange, onSubmit }: ApprovalDialogProps) {
  const [reviewer, setReviewer] = useState("策略审批人");
  const [comment, setComment] = useState("回测指标与规则口径已复核。");

  useEffect(() => {
    if (!open) {
      setReviewer("策略审批人");
      setComment("回测指标与规则口径已复核。");
    }
  }, [open]);

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent>
        <DialogHeader>
          <div className="mb-1 flex items-center gap-2 text-[9px] font-extrabold uppercase tracking-[0.15em] text-primary">
            <ClipboardCheck className="size-3" />
            Review record
          </div>
          <DialogTitle>记录审批意见</DialogTitle>
          <DialogDescription>
            审批记录会与当前回测 run、策略版本和报告关联，便于后续复核。
          </DialogDescription>
        </DialogHeader>
        <div className="space-y-4">
          <div className="space-y-1.5">
            <Label htmlFor="approval-reviewer">审批人</Label>
            <Input
              id="approval-reviewer"
              value={reviewer}
              onChange={(event) => setReviewer(event.target.value)}
            />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="approval-comment">审批意见</Label>
            <Textarea
              id="approval-comment"
              rows={4}
              value={comment}
              onChange={(event) => setComment(event.target.value)}
            />
          </div>
        </div>
        <DialogFooter>
          <Button type="button" variant="outline" onClick={() => onOpenChange(false)}>
            取消
          </Button>
          <Button
            type="button"
            disabled={!reviewer.trim() || !!busy}
            onClick={() => {
              void onSubmit(reviewer.trim(), comment.trim()).then(() => onOpenChange(false));
            }}
          >
            {busy === "approve" ? <Loader2 className="animate-spin" /> : <ClipboardCheck />}
            保存审批
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
