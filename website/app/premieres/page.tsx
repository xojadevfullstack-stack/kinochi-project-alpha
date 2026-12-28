import { Metadata } from "next";
import { fetchApi } from "@/lib/api";
import PremieresClientView from "@/components/premieres/PremieresClientView";

export const dynamic = "force-dynamic";

export const metadata: Metadata = {
  title: "Tez kunda - MediaPlus",
  description: "Kelasi eng kutilgan filmlar va seriallar premyeralari.",
};

export default async function PremieresPage() {
  let initialItems: any[] = [];
  let initialHasMore = false;

  try {
    const res = await fetchApi("/featured/anticipated?page=1&limit=30&include_tv=true").catch(() => ({
      items: [],
      has_more: false,
    }));
    initialItems = Array.isArray(res?.items) ? res.items : [];
    initialHasMore = Boolean(res?.has_more);
  } catch {
    initialItems = [];
    initialHasMore = false;
  }

  return <PremieresClientView initialItems={initialItems} initialHasMore={initialHasMore} />;
}
