import * as Toast from "@radix-ui/react-toast";
import { createContext, useContext, useState } from "react";

import { cn } from "@/lib/cn";

type ToastInput = {
  title: string;
  description?: string;
  tone?: "success" | "error";
};

type ToastItem = ToastInput & { id: number; tone: "success" | "error" };

const ToastContext = createContext<(toast: ToastInput) => void>(() => {});

export function useToast() {
  return useContext(ToastContext);
}

export function ToastProvider({ children }: { children: React.ReactNode }) {
  const [items, setItems] = useState<ToastItem[]>([]);

  function push(toast: ToastInput) {
    const id = Date.now() + Math.random();
    setItems((current) => [...current, { ...toast, id, tone: toast.tone ?? "success" }]);
  }

  return (
    <ToastContext.Provider value={push}>
      <Toast.Provider swipeDirection="right" duration={5000}>
        {children}
        {items.map((item) => (
          <Toast.Root
            key={item.id}
            className={cn(
              "rounded-md border bg-card p-3",
              item.tone === "error" ? "border-rose-400/50" : "border-primary/40",
            )}
            onOpenChange={(open) => {
              if (!open) setItems((current) => current.filter((entry) => entry.id !== item.id));
            }}
          >
            <Toast.Title className="text-sm font-medium text-ink">{item.title}</Toast.Title>
            {item.description ? (
              <Toast.Description className="mt-1 text-xs leading-5 text-muted">{item.description}</Toast.Description>
            ) : null}
            <Toast.Close className="mt-2 text-xs text-muted hover:text-ink">Dismiss</Toast.Close>
          </Toast.Root>
        ))}
        <Toast.Viewport className="fixed bottom-4 right-4 z-50 flex w-[min(22rem,calc(100%-2rem))] flex-col gap-2 outline-none" />
      </Toast.Provider>
    </ToastContext.Provider>
  );
}
