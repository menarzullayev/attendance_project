"use client";

import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";

import { api } from "@/lib/api-client";

type Props = {
  userId: number;
  cameraId?: number;
  onSuccess?: () => void;
};

/**
 * Admin-only button to manually mark a user as present.
 * Used in /person/[id] for false negatives.
 */
export function ManualOverrideButton({
  userId,
  cameraId = 0,
  onSuccess,
}: Props): JSX.Element {
  const [note, setNote] = useState("");
  const [open, setOpen] = useState(false);
  const queryClient = useQueryClient();

  const mutation = useMutation({
    mutationFn: () =>
      api.post("/api/v1/manual/presence", {
        user_id: userId,
        camera_id: cameraId,
        note: note || undefined,
      }),
    onSuccess: () => {
      toast.success("Davomat qo'lda belgilandi");
      setOpen(false);
      setNote("");
      queryClient.invalidateQueries({
        queryKey: ["user-attendance", userId],
      });
      onSuccess?.();
    },
    onError: (err) => {
      toast.error(`Xato: ${(err as Error).message}`);
    },
  });

  if (!open) {
    return (
      <button
        type="button"
        onClick={() => setOpen(true)}
        className="rounded-lg border border-border px-4 py-2 text-sm hover:bg-accent transition-all"
      >
        Qo'lda belgilash
      </button>
    );
  }

  return (
    <div className="rounded-xl border border-border bg-card p-4 shadow-apple-sm space-y-3">
      <p className="text-sm font-medium">
        Bu foydalanuvchini hozir present sifatida belgilash
      </p>
      <textarea
        value={note}
        onChange={(e) => setNote(e.target.value)}
        placeholder="Izoh (ixtiyoriy)"
        className="w-full rounded-lg border border-input bg-background px-3 py-2 text-sm"
        rows={2}
        maxLength={500}
      />
      <div className="flex gap-2 justify-end">
        <button
          type="button"
          onClick={() => setOpen(false)}
          className="rounded-lg border border-border px-3 py-1.5 text-sm hover:bg-accent"
        >
          Bekor
        </button>
        <button
          type="button"
          onClick={() => mutation.mutate()}
          disabled={mutation.isPending}
          className="rounded-lg bg-primary px-3 py-1.5 text-sm text-primary-foreground shadow-apple-sm hover:shadow-apple-md disabled:opacity-50"
        >
          {mutation.isPending ? "Yuborilmoqda..." : "Tasdiqlash"}
        </button>
      </div>
    </div>
  );
}
