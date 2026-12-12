import { Suspense, lazy, useEffect, useState } from "react";
import { ThemeProvider, useTheme } from "next-themes";
import { Moon, Sun } from "lucide-react";
import { SidebarInset, SidebarProvider, SidebarTrigger } from "@/components/ui/sidebar";
import { Separator } from "@/components/ui/separator";
import { Breadcrumb, BreadcrumbItem, BreadcrumbList, BreadcrumbPage, BreadcrumbSeparator } from "@/components/ui/breadcrumb";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { TooltipProvider } from "@/components/ui/tooltip";
import { Toaster } from "@/components/ui/sonner";
import { AppSidebar, NAV, type ViewId } from "@/components/app-sidebar";
import { ErrorBoundary, LoadingBlock } from "@/components/states";
import { api } from "@/api";
import { daysUntil } from "@/lib/words";
import { Live } from "@/views/Live";
import { Review } from "@/views/Review";
import { Investigate } from "@/views/Investigate";
import { Law } from "@/views/Law";
import { Proof } from "@/views/Proof";
import { Decisions } from "@/views/Decisions";
import { Overview } from "@/views/Overview";

// The 3D and chart libraries are large: load them only when those pages open.
const Rings = lazy(() => import("@/views/Rings").then((m) => ({ default: m.Rings })));
const RealData = lazy(() => import("@/views/RealData").then((m) => ({ default: m.RealData })));

const ALL = NAV.flatMap((g) => g.items.map((i) => ({ ...i, group: g.group })));
const fromHash = (): ViewId => (ALL.find((v) => v.id === window.location.hash.slice(1))?.id ?? "overview") as ViewId;

function ThemeToggle() {
  const { resolvedTheme, setTheme } = useTheme();
  return (
    <Button variant="ghost" size="icon" aria-label="Switch light or dark"
            onClick={() => setTheme(resolvedTheme === "dark" ? "light" : "dark")}>
      {resolvedTheme === "dark" ? <Sun /> : <Moon />}
    </Button>
  );
}

function Health() {
  const [ok, setOk] = useState<boolean | null>(null);
  useEffect(() => {
    const ping = () => api.health().then((h) => setOk(h.ok)).catch(() => setOk(false));
    ping();
    const t = setInterval(ping, 20000);
    return () => clearInterval(t);
  }, []);
  return (
    <Badge variant="outline" className="gap-1.5 font-normal">
      <span className={`size-1.5 rounded-full ${ok ? "bg-allow" : ok === false ? "bg-destructive" : "bg-muted-foreground"}`} />
      {ok ? "Service online" : ok === false ? "Service unreachable" : "Connecting"}
    </Badge>
  );
}

export function App() {
  const [view, setView] = useState<ViewId>(fromHash);
  useEffect(() => {
    const on = () => { setView(fromHash()); window.scrollTo(0, 0); };
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  const cur = ALL.find((v) => v.id === view)!;
  useEffect(() => { document.title = `${cur.name} · ShipGate`; }, [cur]);
  const days = daysUntil("2026-12-17");

  return (
    <ThemeProvider attribute="class" defaultTheme="dark" enableSystem={false}>
      <TooltipProvider>
        <SidebarProvider>
          <AppSidebar view={view} />
          <SidebarInset>
            <header className="sticky top-0 z-10 flex h-14 shrink-0 items-center gap-2 border-b bg-background/80 px-4 backdrop-blur">
              <SidebarTrigger className="-ml-1" />
              <Separator orientation="vertical" className="mr-2 h-4" />
              <Breadcrumb>
                <BreadcrumbList>
                  <BreadcrumbItem className="hidden md:block">{cur.group}</BreadcrumbItem>
                  <BreadcrumbSeparator className="hidden md:block" />
                  <BreadcrumbItem><BreadcrumbPage>{cur.name}</BreadcrumbPage></BreadcrumbItem>
                </BreadcrumbList>
              </Breadcrumb>
              <div className="ml-auto flex items-center gap-2">
                {days > 0 && (
                  <a href="#law" className="hidden lg:block">
                    <Badge className="bg-hold/15 text-hold hover:bg-hold/25 border-hold/30" variant="outline">
                      FCC SIM-change rules mandatory in {days} days
                    </Badge>
                  </a>
                )}
                <Health />
                <ThemeToggle />
              </div>
            </header>
            {view === "overview" ? (
              <ErrorBoundary resetKey={view}><Overview /></ErrorBoundary>
            ) : (
            <div className="mx-auto w-full max-w-[1400px] flex-1 p-4 md:p-6 lg:p-8">
              <ErrorBoundary resetKey={view}>
                <Suspense fallback={<LoadingBlock rows={3} height="h-40" />}>
                {view === "live" && <Live />}
                {view === "review" && <Review />}
                {view === "investigate" && <Investigate />}
                {view === "law" && <Law />}
                {view === "rings" && <Rings />}
                {view === "real" && <RealData />}
                {view === "proof" && <Proof />}
                {view === "decisions" && <Decisions />}
                </Suspense>
              </ErrorBoundary>
            </div>
            )}
          </SidebarInset>
        </SidebarProvider>
        <Toaster richColors position="bottom-right" />
      </TooltipProvider>
    </ThemeProvider>
  );
}
