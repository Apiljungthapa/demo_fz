import { useMutation, useQueryClient } from "@tanstack/react-query";
import { api, errorMessage } from "../lib/api";
import { useAuth } from "../lib/auth";
import { plural } from "../lib/format";
import { useToast } from "../lib/toast";
import { ConfirmDialog } from "./ui";

/** Only the owner removes log entries, and only those about bookings (the server checks both). */
export const isRemovable = (action: string) => action.startsWith("booking.");
export const useCanRemoveLogs = () => useAuth().admin?.role === "admin";

/** "Remove these log entries?" Open while `ids` is not null. */
export function RemoveLogsDialog({ ids, onClose, onRemoved }: { ids: number[] | null; onClose: () => void; onRemoved?: () => void }) {
  const queryClient = useQueryClient();
  const toast = useToast();
  const remove = useMutation({
    mutationFn: () => api<{ removed: number }>("/api/admin/audit/remove", { method: "POST", body: { ids } }),
    onSuccess: ({ removed }) => {
      toast.success(`Removed ${plural(removed, "log entry", "log entries")}.`);
      onRemoved?.();
    },
    onError: (e) => toast.error(errorMessage(e)),
    onSettled: () => {
      for (const key of ["audit", "booking-detail"]) queryClient.invalidateQueries({ queryKey: ["admin", key] });
      onClose();
    },
  });
  return (
    <ConfirmDialog
      open={ids !== null}
      title={`Remove ${plural(ids?.length ?? 0, "log entry", "log entries")}?`}
      confirmLabel="Yes, remove"
      danger
      busy={remove.isPending}
      onConfirm={() => remove.mutate()}
      onCancel={onClose}
    >
      <p>This cannot be undone. The booking itself stays. The activity log keeps a note that you removed entries.</p>
    </ConfirmDialog>
  );
}
