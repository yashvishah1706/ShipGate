import { Activity, ScrollText, Sparkles, BookOpenText, ClipboardCheck, Database, Network, SearchCheck, ShieldCheck } from "lucide-react";
import {
  Sidebar, SidebarContent, SidebarFooter, SidebarGroup, SidebarGroupContent, SidebarGroupLabel, SidebarHeader,
  SidebarMenu, SidebarMenuButton, SidebarMenuItem, SidebarRail,
} from "@/components/ui/sidebar";

export const NAV = [
  { group: "Start", items: [
    { id: "overview", name: "Overview", icon: Sparkles },
  ] },
  { group: "Operate", items: [
    { id: "live", name: "Live decisions", icon: Activity },
    { id: "review", name: "Review queue", icon: ClipboardCheck },
    { id: "investigate", name: "Investigate", icon: SearchCheck },
    { id: "decisions", name: "Decisions", icon: ScrollText },
  ] },
  { group: "Evidence", items: [
    { id: "law", name: "The rules", icon: BookOpenText },
    { id: "rings", name: "Fraud rings", icon: Network },
    { id: "real", name: "Real data", icon: Database },
    { id: "proof", name: "Proof", icon: ShieldCheck },
  ] },
] as const;
export type ViewId = (typeof NAV)[number]["items"][number]["id"];

export function AppSidebar({ view }: { view: ViewId }) {
  return (
    <Sidebar collapsible="icon" variant="inset">
      <SidebarHeader>
        <SidebarMenu>
          <SidebarMenuItem>
            <SidebarMenuButton size="lg" render={<a href="#overview" />}>
              <div className="flex aspect-square size-8 items-center justify-center rounded-lg bg-primary text-primary-foreground">
                <ShieldCheck className="size-4" />
              </div>
              <div className="grid flex-1 text-left leading-tight">
                <span className="truncate font-semibold">ShipGate</span>
                <span className="truncate text-xs text-muted-foreground">SIM-swap & order fraud</span>
              </div>
            </SidebarMenuButton>
          </SidebarMenuItem>
        </SidebarMenu>
      </SidebarHeader>
      <SidebarContent>
        {NAV.map((g) => (
          <SidebarGroup key={g.group}>
            <SidebarGroupLabel>{g.group}</SidebarGroupLabel>
            <SidebarGroupContent>
              <SidebarMenu>
                {g.items.map((it) => (
                  <SidebarMenuItem key={it.id}>
                    <SidebarMenuButton isActive={view === it.id} tooltip={it.name} render={<a href={`#${it.id}`} />}>
                      <it.icon />
                      <span>{it.name}</span>
                    </SidebarMenuButton>
                  </SidebarMenuItem>
                ))}
              </SidebarMenu>
            </SidebarGroupContent>
          </SidebarGroup>
        ))}
      </SidebarContent>
      <SidebarFooter>
        <p className="px-2 text-xs leading-relaxed text-muted-foreground group-data-[collapsible=icon]:hidden">
          Built by Yashvi Shah. Carrier accounts are test data; the regulations, complaints, store orders and card
          transactions are real.
        </p>
      </SidebarFooter>
      <SidebarRail />
    </Sidebar>
  );
}
