"use client";

import React, { createContext, useCallback, useContext, useEffect, useState } from "react";
import { BuilderSummary, vobeApi } from "@/lib/api";

interface BuilderContextValue {
  builders: BuilderSummary[];
  activeId: string;
  activeBuilder: BuilderSummary | null;
  loading: boolean;
  error: string | null;
  setActiveId: (id: string) => void;
  reloadBuilders: (selectId?: string) => Promise<void>;
}

const BuilderContext = createContext<BuilderContextValue | null>(null);

const STORAGE_KEY = "vobe_active_builder_id";

export function BuilderProvider({ children }: { children: React.ReactNode }) {
  const [builders, setBuilders] = useState<BuilderSummary[]>([]);
  const [activeId, setActiveIdState] = useState<string>("");
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);

  const setActiveId = useCallback((id: string) => {
    setActiveIdState(id);
    if (typeof window !== "undefined") {
      window.localStorage.setItem(STORAGE_KEY, id);
    }
  }, []);

  const reloadBuilders = useCallback(
    async (selectId?: string) => {
      setLoading(true);
      setError(null);
      try {
        const list = await vobeApi.listBuilders();
        setBuilders(list);

        if (selectId && list.some((b) => b.id === selectId)) {
          setActiveId(selectId);
        } else if (list.length > 0) {
          const saved =
            typeof window !== "undefined" ? window.localStorage.getItem(STORAGE_KEY) : null;
          if (saved && list.some((b) => b.id === saved)) {
            setActiveIdState(saved);
          } else {
            setActiveId(list[0].id);
          }
        }
      } catch (err) {
        setError(err instanceof Error ? err.message : "Failed to load builders");
      } finally {
        setLoading(false);
      }
    },
    [setActiveId]
  );

  useEffect(() => {
    reloadBuilders();
  }, [reloadBuilders]);

  const activeBuilder = builders.find((b) => b.id === activeId) || null;

  return (
    <BuilderContext.Provider
      value={{
        builders,
        activeId,
        activeBuilder,
        loading,
        error,
        setActiveId,
        reloadBuilders,
      }}
    >
      {children}
    </BuilderContext.Provider>
  );
}

export function useActiveBuilder(): BuilderContextValue {
  const ctx = useContext(BuilderContext);
  if (!ctx) {
    throw new Error("useActiveBuilder must be used inside BuilderProvider");
  }
  return ctx;
}
