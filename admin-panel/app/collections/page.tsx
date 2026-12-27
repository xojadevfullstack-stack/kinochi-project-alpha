"use client";

import { useEffect, useMemo, useState } from "react";
import Image from "next/image";
import DraggableModal from "@/components/DraggableModal";
import CollectionFormModal, {
  CollectionMode,
  CollectionRecord,
} from "@/components/CollectionFormModal";
import CollectionItemsModal from "@/components/CollectionItemsModal";
import TmdbCollectionModal from "@/components/TmdbCollectionModal";
import { fetchApi } from "@/lib/api";
import { resolveCollectionMode } from "@/lib/collectionHelpers.mjs";

type FilterTab = "all" | CollectionMode;

const MODE_BADGE: Record<CollectionMode, { label: string; icon: string }> = {
  theme: { label: "Mavzular", icon: "auto_awesome_mosaic" },
  franchise: { label: "Franshizalar", icon: "collections_bookmark" },
  chronology: { label: "Xronologiyalar", icon: "view_timeline" },
  actor: { label: "Aktyorlar", icon: "person" },
  director: { label: "Rejissyorlar", icon: "movie_edit" },
  composer: { label: "Bastakorlar", icon: "music_note" },
  writer: { label: "Ssenaristlar", icon: "edit_note" },
  studio: { label: "Studiyalar", icon: "apartment" },
};

export default function CollectionsAdminPage() {
  const [collections, setCollections] = useState<CollectionRecord[]>([]);
  const [loading, setLoading] = useState(true);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);

  // Filters
  const [activeTab, setActiveTab] = useState<FilterTab>("all");
  const [searchQuery, setSearchQuery] = useState("");
  const [togglingId, setTogglingId] = useState<number | null>(null);

  // Form Modal
  const [formOpen, setFormOpen] = useState(false);
  const [editingCol, setEditingCol] = useState<CollectionRecord | null>(null);

  // Items Manager Modal
  const [itemsCol, setItemsCol] = useState<CollectionRecord | null>(null);
  const [autoCreateOpen, setAutoCreateOpen] = useState(false);

  // Broadcast Modal
  const [broadcastCol, setBroadcastCol] = useState<CollectionRecord | null>(null);
  const [broadcastMsg, setBroadcastMsg] = useState("");
  const [sendingBroadcast, setSendingBroadcast] = useState(false);

  // Delete Confirm Modal
  const [deleteTarget, setDeleteTarget] = useState<CollectionRecord | null>(null);
  const [deleting, setDeleting] = useState(false);

  const loadCollections = async () => {
    try {
      const data = await fetchApi("/collections/admin/all");
      setCollections(Array.isArray(data) ? data : data?.items || []);
      setErrorMsg(null);
    } catch (e: any) {
      setErrorMsg(e.message || "To'plamlarni yuklashda xatolik yuz berdi");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadCollections();
  }, []);

  const countsByMode = useMemo(() => {
    const counts: Record<FilterTab, number> = {
      all: collections.length,
      franchise: 0,
      chronology: 0,
      actor: 0,
      director: 0,
      composer: 0,
      writer: 0,
      studio: 0,
      theme: 0,
    };
    for (const c of collections) {
      const m = resolveCollectionMode(c.category_type, c.is_franchise);
      counts[m] = (counts[m] || 0) + 1;
    }
    return counts;
  }, [collections]);

  const filteredCollections = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return collections.filter((col) => {
      const mode = resolveCollectionMode(col.category_type, col.is_franchise);
      if (activeTab !== "all" && mode !== activeTab) return false;
      if (!q) return true;
      return (
        col.name.toLowerCase().includes(q) ||
        col.slug.toLowerCase().includes(q) ||
        (col.description || "").toLowerCase().includes(q)
      );
    });
  }, [collections, activeTab, searchQuery]);

  const handleToggleActive = async (col: CollectionRecord) => {
    setTogglingId(col.id);
    setErrorMsg(null);
    try {
      await fetchApi(`/collections/${col.id}`, {
        method: "PUT",
        body: JSON.stringify({ is_active: !col.is_active }),
      });
      setCollections((prev) =>
        prev.map((c) => (c.id === col.id ? { ...c, is_active: !col.is_active } : c))
      );
      setSuccessMsg(`"${col.name}" ${!col.is_active ? "faollashtirildi" : "nofaol qilindi"}.`);
    } catch (e: any) {
      setErrorMsg("Holatni o'zgartirishda xato: " + e.message);
    } finally {
      setTogglingId(null);
    }
  };

  const handleConfirmDelete = async () => {
    if (!deleteTarget || deleting) return;
    setDeleting(true);
    try {
      await fetchApi(`/collections/${deleteTarget.id}`, { method: "DELETE" });
      setSuccessMsg(`"${deleteTarget.name}" o'chirildi.`);
      setDeleteTarget(null);
      loadCollections();
    } catch (e: any) {
      setErrorMsg("O'chirishda xato: " + e.message);
    } finally {
      setDeleting(false);
    }
  };

  const handleSendBroadcast = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!broadcastCol || sendingBroadcast) return;
    setSendingBroadcast(true);
    try {
      const res = await fetchApi(`/collections/${broadcastCol.id}/notify-new-item`, {
        method: "POST",
        body: JSON.stringify({ custom_message: broadcastMsg.trim() || undefined }),
      });
      setSuccessMsg(`Xabar jo'natildi! Qamrov: ${res.notified_count || 0} ta obunachi.`);
      setBroadcastCol(null);
      setBroadcastMsg("");
    } catch (e: any) {
      setErrorMsg("Xabar yuborishda xato: " + e.message);
    } finally {
      setSendingBroadcast(false);
    }
  };

  const defaultCreateMode: CollectionMode = activeTab === "all" ? "franchise" : activeTab;
  const createButtonLabel =
    activeTab === "theme"
      ? "Yangi Mavzu"
      : activeTab === "chronology"
      ? "Yangi Xronologiya"
      : "Yangi Franshiza";

  return (
    <div className="p-4 sm:p-6 lg:p-8 max-w-7xl mx-auto space-y-5 pb-20 md:pb-8">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 pb-4 border-b border-white/5">
        <div>
          <h1 className="font-display text-2xl sm:text-3xl font-black text-white">
            Mavzular, To&apos;plamlar &amp; Xronologiyalar
          </h1>
          <p className="text-text-secondary text-xs sm:text-sm mt-1">
            Har bir tur alohida boshqariladi — sayt va bot bilan to&apos;liq sinxron
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => setAutoCreateOpen(true)}
            className="inline-flex items-center justify-center gap-2 bg-white/10 hover:bg-white/15 border border-white/15 text-white font-bold text-sm px-4 py-3 rounded-xl transition-all min-h-[44px]"
          >
            <span className="material-symbols-outlined text-lg">auto_awesome</span>
            <span>Avto-To&apos;plam</span>
          </button>
          <button
            type="button"
            onClick={() => {
              setEditingCol(null);
              setFormOpen(true);
            }}
            className="inline-flex items-center justify-center gap-2 bg-primary-container hover:opacity-90 text-white font-bold text-sm px-5 py-3 rounded-xl transition-all shadow-lg shadow-primary-container/20 min-h-[44px]"
          >
            <span className="material-symbols-outlined text-lg">add</span>
            <span>{createButtonLabel}</span>
          </button>
        </div>
      </div>

      {/* Mode Tabs & Search */}
      <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-3">
        <div className="flex items-center gap-2 overflow-x-auto pb-1 lg:pb-0">
          {(
            [
              { id: "all", label: "Barchasi", count: countsByMode.all },
              { id: "franchise", label: "Franshizalar", count: countsByMode.franchise },
              { id: "chronology", label: "Xronologiyalar", count: countsByMode.chronology },
              { id: "actor", label: "Aktyorlar", count: countsByMode.actor },
              { id: "director", label: "Rejissyorlar", count: countsByMode.director },
              { id: "composer", label: "Bastakorlar", count: countsByMode.composer },
              { id: "writer", label: "Ssenaristlar", count: countsByMode.writer },
              { id: "studio", label: "Studiyalar", count: countsByMode.studio },
              { id: "theme", label: "Mavzular", count: countsByMode.theme },
            ] as { id: FilterTab; label: string; count: number }[]
          ).map((tab) => {
            const active = activeTab === tab.id;
            return (
              <button
                key={tab.id}
                type="button"
                onClick={() => setActiveTab(tab.id)}
                className={`px-3.5 py-2 rounded-xl text-xs font-bold whitespace-nowrap transition-all min-h-[40px] flex items-center gap-1.5 border ${
                  active
                    ? "bg-primary-container text-white border-primary-container shadow-sm"
                    : "bg-surface-container-lowest text-text-secondary border-white/10 hover:text-white hover:border-white/20"
                }`}
              >
                <span>{tab.label}</span>
                <span
                  className={`px-1.5 py-0.5 rounded-md text-[10px] ${
                    active ? "bg-black/25 text-white" : "bg-white/5 text-text-secondary"
                  }`}
                >
                  {tab.count}
                </span>
              </button>
            );
          })}
        </div>

        <div className="relative w-full lg:w-72">
          <input
            type="text"
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            placeholder="Nomi yoki slug bo'yicha qidirish..."
            className="w-full bg-surface-container-lowest border border-white/10 rounded-xl pl-9 pr-3 py-2 text-xs sm:text-sm text-white focus:border-primary-container outline-none min-h-[40px]"
          />
          <span className="material-symbols-outlined absolute left-2.5 top-2.5 text-text-secondary text-lg">
            search
          </span>
        </div>
      </div>

      {successMsg && (
        <div className="p-3.5 bg-emerald-500/15 border border-emerald-500/30 rounded-2xl text-xs sm:text-sm text-emerald-200 flex items-center justify-between gap-2">
          <span>{successMsg}</span>
          <button type="button" onClick={() => setSuccessMsg(null)} className="p-1">
            ✕
          </button>
        </div>
      )}

      {errorMsg && (
        <div className="p-3.5 bg-red-500/15 border border-red-500/30 rounded-2xl text-xs sm:text-sm text-red-200 flex items-center justify-between gap-2">
          <span>{errorMsg}</span>
          <button type="button" onClick={() => setErrorMsg(null)} className="p-1">
            ✕
          </button>
        </div>
      )}

      {loading ? (
        <div className="text-center py-16 text-text-secondary">Yuklanmoqda...</div>
      ) : filteredCollections.length === 0 ? (
        <div className="text-center py-16 text-text-secondary bg-surface-container-lowest border border-white/5 rounded-2xl">
          Ushbu bo&apos;limda to&apos;plamlar topilmadi
        </div>
      ) : (
        <div className="bg-surface-container-lowest border border-white/5 rounded-2xl overflow-hidden shadow-2xl">
          {/* Mobile Cards (< md) */}
          <div className="md:hidden divide-y divide-white/5">
            {filteredCollections.map((col) => {
              const mode = resolveCollectionMode(col.category_type, col.is_franchise);
              const badge = MODE_BADGE[mode];
              return (
                <div key={col.id} className="p-4 space-y-3">
                  <div className="flex items-start gap-3">
                    <div className="w-12 h-16 rounded-lg bg-surface-container-high overflow-hidden relative shrink-0 border border-white/10">
                      {col.poster_url || col.banner_url ? (
                        <Image
                          src={col.poster_url || col.banner_url || ""}
                          alt={col.name}
                          fill
                          sizes="48px"
                          className="object-cover"
                        />
                      ) : (
                        <div className="w-full h-full flex items-center justify-center text-white/20">
                          <span className="material-symbols-outlined">movie</span>
                        </div>
                      )}
                    </div>
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center justify-between gap-2">
                        <span className="inline-flex items-center gap-1 text-[10px] font-bold px-2 py-0.5 rounded-md bg-primary-container/15 text-primary-container border border-primary-container/30">
                          <span className="material-symbols-outlined text-xs">{badge.icon}</span>
                          {badge.label}
                        </span>
                        <button
                          type="button"
                          disabled={togglingId === col.id}
                          onClick={() => handleToggleActive(col)}
                          className={`text-[10px] px-2 py-0.5 rounded-full font-bold ${
                            col.is_active
                              ? "bg-emerald-500/20 text-emerald-300"
                              : "bg-red-500/20 text-red-300"
                          }`}
                        >
                          {col.is_active ? "Faol" : "Nofaol"}
                        </button>
                      </div>
                      <div className="font-bold text-white text-sm truncate mt-1">{col.name}</div>
                      <div className="text-[11px] font-mono text-text-secondary">
                        /{col.slug} • {col.items_count} ta qism
                      </div>
                    </div>
                  </div>
                  <div className="grid grid-cols-2 gap-2">
                    <button
                      type="button"
                      onClick={() => setItemsCol(col)}
                      className="py-2 px-3 rounded-xl bg-primary-container text-white text-xs font-bold min-h-[40px]"
                    >
                      Tarkib ({col.items_count})
                    </button>
                    <button
                      type="button"
                      onClick={() => setBroadcastCol(col)}
                      className="py-2 px-3 rounded-xl bg-white/5 border border-white/10 text-white text-xs font-semibold min-h-[40px]"
                    >
                      🔔 Xabar
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        setEditingCol(col);
                        setFormOpen(true);
                      }}
                      className="py-2 px-3 rounded-xl bg-white/5 border border-white/10 text-text-secondary text-xs min-h-[40px]"
                    >
                      Tahrirlash
                    </button>
                    <button
                      type="button"
                      onClick={() => setDeleteTarget(col)}
                      className="py-2 px-3 rounded-xl bg-red-500/10 border border-red-500/20 text-red-400 text-xs min-h-[40px]"
                    >
                      O&apos;chirish
                    </button>
                  </div>
                </div>
              );
            })}
          </div>

          {/* Desktop Table (md+) */}
          <div className="hidden md:block overflow-x-auto">
            <table className="w-full text-left border-collapse text-sm">
              <thead>
                <tr className="border-b border-white/5 bg-white/[0.02] text-text-secondary font-bold text-xs uppercase tracking-wider">
                  <th className="py-3.5 px-4">Nomi</th>
                  <th className="py-3.5 px-4">Turi</th>
                  <th className="py-3.5 px-4">Qismlar</th>
                  <th className="py-3.5 px-4">Holat</th>
                  <th className="py-3.5 px-4 text-right">Amallar</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-white/5">
                {filteredCollections.map((col) => {
                  const mode = resolveCollectionMode(col.category_type, col.is_franchise);
                  const badge = MODE_BADGE[mode];
                  return (
                    <tr key={col.id} className="hover:bg-white/[0.02] transition-colors">
                      <td className="py-3 px-4 flex items-center gap-3">
                        <div className="w-10 h-14 rounded-lg bg-surface-container-high overflow-hidden relative shrink-0 border border-white/10">
                          {col.poster_url || col.banner_url ? (
                            <Image
                              src={col.poster_url || col.banner_url || ""}
                              alt={col.name}
                              fill
                              sizes="40px"
                              className="object-cover"
                            />
                          ) : (
                            <div className="w-full h-full flex items-center justify-center text-white/20">
                              <span className="material-symbols-outlined text-lg">movie</span>
                            </div>
                          )}
                        </div>
                        <div className="min-w-0">
                          <div className="font-bold text-white text-base truncate">{col.name}</div>
                          <div className="text-[11px] font-mono text-text-secondary">/{col.slug}</div>
                        </div>
                      </td>
                      <td className="py-3 px-4">
                        <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-white/5 border border-white/10 text-xs font-semibold text-white">
                          <span className="material-symbols-outlined text-sm text-primary-container">
                            {badge.icon}
                          </span>
                          {badge.label}
                        </span>
                      </td>
                      <td className="py-3 px-4">
                        <span className="inline-flex items-center gap-1 bg-primary-container/20 text-white font-bold px-2.5 py-1 rounded-lg border border-primary-container/30 text-xs">
                          🎬 {col.items_count} ta
                        </span>
                      </td>
                      <td className="py-3 px-4">
                        <button
                          type="button"
                          disabled={togglingId === col.id}
                          onClick={() => handleToggleActive(col)}
                          className={`text-xs px-2.5 py-1 rounded-full font-bold transition-opacity ${
                            col.is_active
                              ? "bg-emerald-500/20 text-emerald-400 hover:opacity-80"
                              : "bg-red-500/20 text-red-400 hover:opacity-80"
                          }`}
                          title="Faol/Nofaol almashtirish"
                        >
                          {togglingId === col.id ? "..." : col.is_active ? "Faol" : "Nofaol"}
                        </button>
                      </td>
                      <td className="py-3 px-4 text-right">
                        <div className="inline-flex items-center gap-1.5">
                          <button
                            type="button"
                            onClick={() => setBroadcastCol(col)}
                            className="px-2.5 py-1.5 rounded-lg bg-white/5 hover:bg-primary-container/20 border border-white/10 hover:border-primary-container/40 text-white text-xs font-semibold flex items-center gap-1"
                          >
                            <span className="material-symbols-outlined text-sm">notifications_active</span>
                            <span>Xabar</span>
                          </button>
                          <button
                            type="button"
                            onClick={() => setItemsCol(col)}
                            className="px-3 py-1.5 rounded-lg bg-primary-container text-white text-xs font-bold hover:opacity-90 flex items-center gap-1"
                          >
                            <span className="material-symbols-outlined text-sm">{badge.icon}</span>
                            <span>Tarkib ({col.items_count})</span>
                          </button>
                          <button
                            type="button"
                            onClick={() => {
                              setEditingCol(col);
                              setFormOpen(true);
                            }}
                            className="p-1.5 rounded-lg bg-white/5 hover:bg-white/15 text-text-secondary hover:text-white"
                            title="Tahrirlash"
                          >
                            <span className="material-symbols-outlined text-lg">edit</span>
                          </button>
                          <button
                            type="button"
                            onClick={() => setDeleteTarget(col)}
                            className="p-1.5 rounded-lg bg-red-500/10 hover:bg-red-500/20 text-red-400"
                            title="O'chirish"
                          >
                            <span className="material-symbols-outlined text-lg">delete</span>
                          </button>
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* Create / Edit Modal */}
      <CollectionFormModal
        isOpen={formOpen}
        editingCollection={editingCol}
        defaultMode={defaultCreateMode}
        onClose={() => setFormOpen(false)}
        onSaved={(msg) => {
          setSuccessMsg(msg);
          loadCollections();
        }}
      />

      {/* Items Manager Modal */}
      <CollectionItemsModal
        collection={itemsCol}
        onClose={() => setItemsCol(null)}
        onChanged={loadCollections}
        onNotify={(msg) => setSuccessMsg(msg)}
      />

      {/* Delete Confirm Modal */}
      <DraggableModal
        isOpen={Boolean(deleteTarget)}
        onClose={() => !deleting && setDeleteTarget(null)}
        preventClose={deleting}
        title="O'chirishni tasdiqlang"
        maxWidthClass="max-w-sm"
        footer={
          <div className="flex justify-end gap-2">
            <button
              type="button"
              onClick={() => setDeleteTarget(null)}
              disabled={deleting}
              className="px-4 py-2 rounded-xl border border-white/10 text-xs text-text-secondary min-h-[40px]"
            >
              Bekor
            </button>
            <button
              type="button"
              onClick={handleConfirmDelete}
              disabled={deleting}
              className="px-4 py-2 rounded-xl bg-primary-container text-white text-xs font-bold min-h-[40px]"
            >
              {deleting ? "O'chirilmoqda..." : "O'chirish"}
            </button>
          </div>
        }
      >
        <p className="text-sm text-text-secondary">
          <span className="font-bold text-white">&ldquo;{deleteTarget?.name}&rdquo;</span> ni va uning
          barcha ichki tartiblarini o&apos;chirmoqchimisiz? Kinolar bazadan o&apos;chmaydi.
        </p>
      </DraggableModal>

      {/* Broadcast Modal */}
      <DraggableModal
        isOpen={Boolean(broadcastCol)}
        onClose={() => !sendingBroadcast && setBroadcastCol(null)}
        title={`Obunachilarga xabar: ${broadcastCol?.name || ""}`}
        maxWidthClass="max-w-md"
        footer={
          <div className="flex justify-end gap-2">
            <button
              type="button"
              onClick={() => setBroadcastCol(null)}
              className="px-4 py-2 rounded-xl border border-white/10 text-xs text-text-secondary min-h-[40px]"
            >
              Bekor qilish
            </button>
            <button
              type="submit"
              form="col-broadcast-form"
              disabled={sendingBroadcast}
              className="px-5 py-2 rounded-xl bg-primary-container text-white text-xs font-bold min-h-[40px]"
            >
              {sendingBroadcast ? "Yuborilmoqda..." : "Yuborish"}
            </button>
          </div>
        }
      >
        <form id="col-broadcast-form" onSubmit={handleSendBroadcast}>
          <label className="block text-xs text-text-secondary mb-1.5">
            Maxsus xabar matni (ixtiyoriy)
          </label>
          <textarea
            rows={3}
            value={broadcastMsg}
            onChange={(e) => setBroadcastMsg(e.target.value)}
            placeholder="Masalan: Yangi qism qo'shildi, hoziroq tomosha qiling!"
            className="w-full bg-surface-container border border-white/10 rounded-xl p-3 text-sm text-white focus:border-primary-container outline-none"
          />
        </form>
      </DraggableModal>
      <TmdbCollectionModal
        isOpen={autoCreateOpen}
        collectionId={null}
        collectionName=""
        onClose={() => setAutoCreateOpen(false)}
        onApplied={(msg) => {
          setSuccessMsg(msg);
          loadCollections();
        }}
      />
    </div>
  );
}
