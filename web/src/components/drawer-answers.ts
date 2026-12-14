/** The drawer's clipboard: a copied command, or a toast naming it where the browser blocks the copy. */
import { showToast } from "@/components/feedback";

export async function copyText(text: string): Promise<void> {
  try {
    await navigator.clipboard.writeText(text);
    showToast("Command copied");
  } catch {
    showToast(`Copy was blocked here. Command: ${text}`, "error");
  }
}
