import Link from "next/link";
import type { ReactNode } from "react";

import {
  Activity,
  BarChart3,
  Building2,
  Camera,
  ClipboardList,
  FileText,
  Home,
  Settings as SettingsIcon,
  Users,
  UserCircle,
} from "lucide-react";

const navItems = [
  { href: "/dashboard", label: "Dashboard", Icon: Home },
  { href: "/live", label: "Live Feed", Icon: Activity },
  { href: "/today", label: "Today", Icon: ClipboardList },
  { href: "/reports", label: "Reports", Icon: FileText },
  { href: "/analytics", label: "Analytics", Icon: BarChart3 },
  { href: "/departments", label: "Departments", Icon: Building2 },
  { href: "/cameras", label: "Cameras", Icon: Camera },
  { href: "/users", label: "Users", Icon: Users },
  { href: "/audit-log", label: "Audit Log", Icon: UserCircle },
  { href: "/settings", label: "Settings", Icon: SettingsIcon },
] as const;

type Props = {
  children: ReactNode;
};

export default function DashboardLayout({ children }: Props): JSX.Element {
  return (
    <div className="flex min-h-screen">
      <aside className="w-64 border-r border-border bg-card p-4">
        <Link href="/dashboard" className="block px-2 py-4">
          <span className="text-lg font-bold">SAS</span>
          <span className="ml-2 text-sm text-muted-foreground">sammu.uz</span>
        </Link>
        <nav className="mt-4 flex flex-col gap-1">
          {navItems.map(({ href, label, Icon }) => (
            <Link
              key={href}
              href={href as never}
              className="flex items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium text-muted-foreground hover:bg-accent hover:text-foreground transition-colors duration-200"
            >
              <Icon className="h-4 w-4" />
              <span>{label}</span>
            </Link>
          ))}
        </nav>
      </aside>
      <main className="flex-1 p-8">{children}</main>
    </div>
  );
}
