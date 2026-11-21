"use client";

import { useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { toast } from "sonner";

import { api } from "@/lib/api-client";
import { formatDateTime } from "@/lib/utils";

type ReportJob = {
  job_id: string;
  status: "queued" | "running" | "complete" | "failed";
};

type ReportStatus = {
  job_id: string;
  status: "queued" | "running" | "complete" | "failed";
  progress: number;
  download_url: string | null;
  error: string | null;
  created_at: string;
  completed_at: string | null;
};

export default function ReportsPage(): JSX.Element {
  const [dateFrom, setDateFrom] = useState<string>(
    new Date().toISOString().slice(0, 10),
  );
  const [dateTo, setDateTo] = useState<string>("");
  const [format, setFormat] = useState<"pdf" | "xlsx" | "csv">("pdf");
  const [activeJobId, setActiveJobId] = useState<string | null>(null);

  const generateMutation = useMutation({
    mutationFn: async () =>
      api.post<ReportJob>("/api/v1/reports/generate", {
        date_from: dateFrom,
        date_to: dateTo || undefined,
        format,
        report_type: dateTo ? "range" : "daily",
      }),
    onSuccess: (data) => {
      setActiveJobId(data.job_id);
      toast.success("Hisobot tayyorlanmoqda...");
    },
    onError: (err) => {
      toast.error(`Xato: ${(err as Error).message}`);
    },
  });

  const { data: jobStatus } = useQuery({
    queryKey: ["report-status", activeJobId],
    queryFn: () => api.get<ReportStatus>(`/api/v1/reports/${activeJobId}`),
    enabled: !!activeJobId,
    refetchInterval: (q) => {
      const d = q.state.data;
      return d?.status === "complete" || d?.status === "failed" ? false : 2000;
    },
  });

  return (
    <div className="space-y-8">
      <div>
        <h1 className="text-3xl font-bold tracking-tight">Hisobotlar</h1>
        <p className="mt-2 text-muted-foreground">
          Davomat hisobotlarini PDF, Excel yoki CSV formatida yuklab oling
        </p>
      </div>

      <div className="rounded-2xl border border-border bg-card p-6 shadow-apple-sm">
        <h2 className="text-lg font-semibold mb-4">Yangi hisobot</h2>
        <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
          <div>
            <label htmlFor="date-from" className="block text-sm font-medium">
              Boshlanish sanasi
            </label>
            <input
              id="date-from"
              type="date"
              value={dateFrom}
              onChange={(e) => setDateFrom(e.target.value)}
              className="mt-1 w-full rounded-lg border border-input bg-background px-3 py-2 text-sm"
            />
          </div>
          <div>
            <label htmlFor="date-to" className="block text-sm font-medium">
              Tugash sanasi (ixtiyoriy)
            </label>
            <input
              id="date-to"
              type="date"
              value={dateTo}
              onChange={(e) => setDateTo(e.target.value)}
              className="mt-1 w-full rounded-lg border border-input bg-background px-3 py-2 text-sm"
            />
          </div>
          <div>
            <label htmlFor="format" className="block text-sm font-medium">
              Format
            </label>
            <select
              id="format"
              value={format}
              onChange={(e) => setFormat(e.target.value as typeof format)}
              className="mt-1 w-full rounded-lg border border-input bg-background px-3 py-2 text-sm"
            >
              <option value="pdf">PDF</option>
              <option value="xlsx">Excel (XLSX)</option>
              <option value="csv">CSV</option>
            </select>
          </div>
        </div>

        <button
          type="button"
          onClick={() => generateMutation.mutate()}
          disabled={generateMutation.isPending || !dateFrom}
          className="mt-4 rounded-lg bg-primary px-6 py-2 text-sm font-medium text-primary-foreground shadow-apple-sm transition-all hover:shadow-apple-md disabled:opacity-50"
        >
          {generateMutation.isPending ? "Yuborilmoqda..." : "Generatsiya qilish"}
        </button>
      </div>

      {jobStatus && (
        <div className="rounded-2xl border border-border bg-card p-6 shadow-apple-sm">
          <h3 className="font-semibold">
            Job: {jobStatus.job_id.slice(0, 8)}...
          </h3>
          <div className="mt-4 space-y-3">
            <div className="flex items-center gap-3">
              <span
                className={
                  "inline-flex h-2 w-2 rounded-full " +
                  (jobStatus.status === "complete"
                    ? "bg-green-500"
                    : jobStatus.status === "failed"
                      ? "bg-red-500"
                      : "bg-blue-500 animate-pulse")
                }
              />
              <span className="capitalize text-sm">{jobStatus.status}</span>
              <span className="text-xs text-muted-foreground ml-auto">
                {jobStatus.progress}%
              </span>
            </div>

            <div className="h-2 w-full overflow-hidden rounded-full bg-muted">
              <div
                className="h-full bg-primary transition-all duration-300 ease-apple-spring"
                style={{ width: `${jobStatus.progress}%` }}
              />
            </div>

            <div className="text-xs text-muted-foreground">
              Boshlangan: {formatDateTime(jobStatus.created_at)}
              {jobStatus.completed_at && (
                <> · Tugagan: {formatDateTime(jobStatus.completed_at)}</>
              )}
            </div>

            {jobStatus.status === "complete" && jobStatus.download_url && (
              <a
                href={jobStatus.download_url}
                download
                className="inline-block mt-2 rounded-lg bg-primary px-4 py-2 text-sm font-medium text-primary-foreground"
              >
                Yuklab olish
              </a>
            )}

            {jobStatus.status === "failed" && jobStatus.error && (
              <p className="text-sm text-destructive">{jobStatus.error}</p>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
