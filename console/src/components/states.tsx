import { Component, type ReactNode } from "react";
import { AlertTriangle, RefreshCw } from "lucide-react";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";

export function ErrorState({ title = "This section could not load", message, onRetry }: { title?: string; message: string; onRetry?: () => void }) {
  return (
    <Alert variant="destructive">
      <AlertTriangle />
      <AlertTitle>{title}</AlertTitle>
      <AlertDescription>
        <p>{message}</p>
        {onRetry && <Button variant="outline" size="sm" className="mt-2" onClick={onRetry}><RefreshCw /> Try again</Button>}
      </AlertDescription>
    </Alert>
  );
}

export function LoadingBlock({ rows = 3, height = "h-24" }: { rows?: number; height?: string }) {
  return <div className="grid gap-3">{Array.from({ length: rows }, (_, i) => <Skeleton key={i} className={`${height} w-full rounded-xl`} />)}</div>;
}

// One failing view must not take the whole console down.
export class ErrorBoundary extends Component<{ children: ReactNode; resetKey?: string }, { err: Error | null }> {
  state = { err: null as Error | null };
  static getDerivedStateFromError(err: Error) { return { err }; }
  componentDidCatch(err: Error) {
    // A tab left open across a deploy asks for a file the new build renamed.
    // Reload once to pick up the new version instead of showing an error.
    if (/dynamically imported module|Importing a module script failed/i.test(err.message)) {
      try {
        const last = Number(sessionStorage.getItem("sg-reload") ?? 0);
        if (Date.now() - last > 15000) { sessionStorage.setItem("sg-reload", String(Date.now())); window.location.reload(); }
      } catch { /* storage blocked: leave the error with its retry button */ }
    }
  }
  componentDidUpdate(prev: { resetKey?: string }) {
    if (prev.resetKey !== this.props.resetKey && this.state.err) this.setState({ err: null });
  }
  render() {
    if (this.state.err) {
      return <ErrorState title="Something on this page broke" message={this.state.err.message}
                         onRetry={() => this.setState({ err: null })} />;
    }
    return this.props.children;
  }
}
