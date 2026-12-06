"use client";

import { ErrorState } from "@/components/ui";

export default function GlobalError({ error, reset }: { error: Error & { digest?: string }; reset: () => void }) {
  return (
    <div className="rounded-lg border border-line bg-panel">
      <ErrorState message={`Something went wrong rendering this view: ${error.message}`} onRetry={reset} />
    </div>
  );
}
