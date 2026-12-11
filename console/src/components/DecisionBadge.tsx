import { Badge } from "@/components/ui/badge";
import { cn } from "@/lib/utils";

const STYLE: Record<string, string> = {
  HOLD: "bg-hold text-primary-foreground border-transparent",
  ALLOW: "bg-transparent text-allow border-allow/50",
  ABSTAIN: "bg-transparent text-esc border-esc/50",
};
const WORD: Record<string, string> = { HOLD: "Held", ALLOW: "Released", ABSTAIN: "Escalated" };

export function DecisionBadge({ d, long, className }: { d: string; long?: boolean; className?: string }) {
  return (
    <Badge variant="outline" className={cn("font-medium", STYLE[d], className)}>
      {long && d === "HOLD" ? "Held for review" : WORD[d] ?? d}
    </Badge>
  );
}
