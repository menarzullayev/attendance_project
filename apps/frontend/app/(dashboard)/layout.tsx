"use client";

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
  LogOut,
  Settings as SettingsIcon,
  Users,
  UserCircle,
} from "lucide-react";

import { AuthGate } from "@/components/auth-gate";
import { useAuthStore } from "@/stores/auth-store";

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

function Sidebar(): JSX.Element {
  const { user, logout } = useAuthStore();
  return (
    <aside className="flex h-screen w-64 flex-col border-r border-border bg-card">
      <Link href="/dashboard" className="block px-6 py-5">
        <span className="text-lg font-bold tracking-tight">SAS</span>
        <span className="ml-2 text-xs text-muted-foreground">sammu.uz</span>
      </Link>

      <nav className="flex-1 px-3 py-2 flex flex-col gap-1">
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

      {user && (
        <div className="border-t border-border px-4 py-3">
          <div className="flex items-center justify-between">
            <div className="min-w-0">
              <p className="truncate text-sm font-medium">{user.email}</p>
              <p className="text-xs text-muted-foreground capitalize">{user.role}</p>
            </div>
            <button
              onClick={logout}
              className="ml-2 rounded p-1.5 text-muted-foreground hover:bg-accent hover:text-foreground"
              title="Chiqish"
            >
              <LogOut className="h-4 w-4" />
            </button>
          </div>
        </div>
      )}
    </aside>
  );
}

export default function DashboardLayout({ children }: Props): JSX.Element {
  return (
    <AuthGate>
      <div className="flex min-h-screen">
        <Sidebar />
        <main className="flex-1 overflow-auto p-8">{children}</main>
      </div>
    </AuthGate>
  );
}
