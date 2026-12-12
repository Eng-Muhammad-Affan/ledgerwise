import { useState } from "react";
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription, DialogFooter } from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";

export function DecisionDialog({ target, onClose, onSubmit, summary }) {
  const [comment, setComment] = useState("");
  const [busy, setBusy] = useState(false);
  const go = async (decision) => { setBusy(true); try { await onSubmit(target, decision, comment); setComment(""); } finally { setBusy(false); } };
  return (
    <Dialog open={!!target} onOpenChange={(o) => !o && onClose()}>
      <DialogContent data-testid="decision-dialog">
        <DialogHeader><DialogTitle>Review request</DialogTitle><DialogDescription>{target && summary(target)}</DialogDescription></DialogHeader>
        <Textarea placeholder="Comment (shown to the employee)" value={comment} onChange={(e) => setComment(e.target.value)} data-testid="decision-comment-input" />
        <DialogFooter className="gap-2">
          <Button variant="outline" className="border-rose-200 text-rose-700 hover:bg-rose-50" disabled={busy} onClick={() => go("REJECTED")} data-testid="decision-reject-button">Reject</Button>
          <Button disabled={busy} onClick={() => go("APPROVED")} data-testid="decision-approve-button">Approve</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
