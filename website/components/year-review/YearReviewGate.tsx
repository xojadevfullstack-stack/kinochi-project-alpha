"use client";

import { useEffect, useState } from "react";
import { API_URL } from "@/lib/api";
import { useAuth } from "@/lib/auth/AuthProvider";
import { getToken } from "@/lib/auth/tokenStorage";
import YearReviewModal, { YearReviewPayload } from "./YearReviewModal";
import {
  YEAR_REVIEW_YEAR,
  hasYearReviewCompleted,
  isPreviewQuery,
  markYearReviewCompleted,
  shouldAutoOpenYearReview,
} from "./yearReviewHelpers.mjs";

export default function YearReviewGate() {
  const { status } = useAuth();
  const [payload, setPayload] = useState<YearReviewPayload | null>(null);
  const [isOpen, setIsOpen] = useState(false);

  useEffect(() => {
    if (status === "loading") return;
    let cancelled = false;
    const preview = isPreviewQuery(window.location.search);
    const alreadyDone = hasYearReviewCompleted(window.localStorage);

    if (alreadyDone && !preview) {
      return;
    }

    const load = async () => {
      try {
        const headers: HeadersInit = {};
        const token = getToken();
        if (token) {
          headers["Authorization"] = `Bearer ${token}`;
        }
        const qs = preview ? "?preview=1" : "";
        const res = await fetch(`${API_URL}/statistics/year-review/${YEAR_REVIEW_YEAR}${qs}`, {
          headers,
          cache: "no-store",
        });
        if (!res.ok) return;
        const data = (await res.json()) as YearReviewPayload;
        if (cancelled) return;
        if (shouldAutoOpenYearReview(data, { alreadyDone, preview })) {
          setPayload(data);
          setIsOpen(true);
        }
      } catch {
        // Fail open — never block site access if backend is unavailable
      }
    };

    load();
    return () => {
      cancelled = true;
    };
  }, [status]);

  if (!isOpen || !payload) return null;

  const handleComplete = () => {
    markYearReviewCompleted(window.localStorage);
    setIsOpen(false);
  };

  return <YearReviewModal data={payload} onComplete={handleComplete} />;
}
