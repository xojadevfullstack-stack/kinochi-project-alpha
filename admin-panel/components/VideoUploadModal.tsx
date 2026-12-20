"use client";

import { useState, useRef, useEffect } from "react";
import { fetchApi, uploadWithProgress } from "@/lib/api";
import DraggableModal from "@/components/DraggableModal";
import FileDropzone from "@/components/FileDropzone";
import { parseTelegramMessageId, validateVideoFile } from "@/lib/videoUploadHelpers.mjs";

interface VideoUploadModalProps {
  isOpen: boolean;
  onClose: () => void;
  entityName: string;
  entityId: number | null;
  uploadEndpoint: string;
  linkEndpoint: string;
  onSuccess: () => void;
  supportsParts?: boolean;
}

type UploadPhase =
  | "idle"
  | "uploading"
  | "processing"
  | "done"
  | "failed";

export default function VideoUploadModal({
  isOpen,
  onClose,
  entityName,
  entityId,
  uploadEndpoint,
  linkEndpoint,
  onSuccess,
  supportsParts = false,
}: VideoUploadModalProps) {
  const [uploadMethod, setUploadMethod] = useState<"file" | "message">("file");
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [messageId, setMessageId] = useState("");
  const [language, setLanguage] = useState("O'zbekcha");
  const [partNumber, setPartNumber] = useState("");
  const [replaceExisting, setReplaceExisting] = useState(false);
  const [replaceReason, setReplaceReason] = useState("");

  const [phase, setPhase] = useState<UploadPhase>("idle");
  const [uploadProgress, setUploadProgress] = useState(0);
  const [jobProgress, setJobProgress] = useState(0);
  const [jobId, setJobId] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const pollingRef = useRef<ReturnType<typeof setInterval> | null>(null);

  useEffect(() => {
    if (phase === "processing" && jobId && entityId != null) {
      pollingRef.current = setInterval(async () => {
        try {
          const statusEndpoint = uploadEndpoint.replace("/upload-video", `/upload-jobs/${jobId}`);
          const job = await fetchApi(statusEndpoint);

          if (job.status === "done") {
            clearInterval(pollingRef.current!);
            setJobProgress(100);
            setPhase("done");
            onSuccess();
          } else if (job.status === "failed") {
            clearInterval(pollingRef.current!);
            setPhase("failed");
            setErrorMsg(job.error || "Telegram'ga yuklashda xato yuz berdi.");
          } else {
            setJobProgress(job.progress ?? 50);
          }
        } catch (e: any) {
          console.warn("Polling error:", e.message);
        }
      }, 3000);

      return () => {
        if (pollingRef.current) clearInterval(pollingRef.current);
      };
    }
  }, [phase, jobId, entityId, uploadEndpoint, onSuccess]);

  useEffect(() => {
    if (!isOpen) {
      if (pollingRef.current) clearInterval(pollingRef.current);
      setPhase("idle");
      setUploadProgress(0);
      setJobProgress(0);
      setJobId(null);
      setErrorMsg(null);
      setSelectedFile(null);
      setMessageId("");
      setPartNumber("");
      setReplaceExisting(false);
      setReplaceReason("");
    }
  }, [isOpen]);

  const isBusy = phase === "uploading" || phase === "processing";

  const handleClose = () => {
    if (isBusy) return;
    onClose();
  };

  const handleFilePicked = (file: File | null) => {
    setErrorMsg(null);
    if (!file) {
      setSelectedFile(null);
      return;
    }
    const check = validateVideoFile(file);
    if (!check.ok) {
      setSelectedFile(null);
      setPhase("failed");
      setErrorMsg(check.error || "Noto'g'ri video fayl.");
      return;
    }
    if (phase === "failed") setPhase("idle");
    setSelectedFile(file);
  };

  const submitVideo = async () => {
    setErrorMsg(null);
    const parsedPart = partNumber.trim() ? Number.parseInt(partNumber.trim(), 10) : null;
    if (partNumber.trim() && (!parsedPart || parsedPart < 1)) {
      setPhase("failed");
      setErrorMsg("Qism raqami 1 dan katta butun son bo'lishi kerak.");
      return;
    }

    try {
      if (uploadMethod === "file") {
        const check = validateVideoFile(selectedFile);
        if (!check.ok || !selectedFile) {
          setPhase("failed");
          setErrorMsg(check.error || "Iltimos, video faylni tanlang.");
          return;
        }

        setPhase("uploading");
        setUploadProgress(0);

        const extraData: Record<string, string> = { language: language.trim() };
        if (supportsParts && parsedPart) {
          extraData.part_number = String(parsedPart);
        }

        const response = await uploadWithProgress(
          uploadEndpoint,
          selectedFile,
          (pct) => setUploadProgress(pct),
          extraData
        );

        if (response?.job_id) {
          setJobId(response.job_id);
          setJobProgress(5);
          setPhase("processing");
        } else {
          setPhase("done");
          onSuccess();
        }
      } else {
        const inputStr = messageId.trim();
        const parsedId = parseTelegramMessageId(inputStr);
        if (!parsedId) {
          setPhase("failed");
          setErrorMsg("Iltimos, yaroqli Telegram xabar ID sini yoki to'liq linkni kiriting.");
          return;
        }
        if (replaceExisting && !replaceReason.trim()) {
          setPhase("failed");
          setErrorMsg("Videoni almashtirish uchun sabab kiritilishi shart.");
          return;
        }

        setPhase("uploading");

        const payload: Record<string, any> = {
          message_id: parsedId,
          source_url: inputStr,
          language: language.trim(),
        };
        if (supportsParts && parsedPart) payload.part_number = parsedPart;
        if (replaceExisting) {
          payload.replace = true;
          payload.reason = replaceReason.trim();
        }

        await fetchApi(linkEndpoint, {
          method: "POST",
          body: JSON.stringify(payload),
        });
        setPhase("done");
        onSuccess();
        setTimeout(() => onClose(), 1200);
      }
    } catch (e: any) {
      setPhase("failed");
      setErrorMsg(e.message || "Noma'lum xato");
    }
  };

  const parsedLinkId = uploadMethod === "message" ? parseTelegramMessageId(messageId) : null;
  const isSubmitDisabled =
    isBusy ||
    !language.trim() ||
    (uploadMethod === "file" ? !selectedFile : !parsedLinkId || (replaceExisting && !replaceReason.trim()));

  const renderProgress = () => {
    if (phase === "uploading") {
      return (
        <div className="mt-4 p-4 bg-surface-container rounded-xl border border-white/10">
          <div className="flex justify-between text-xs text-text-secondary mb-2 font-medium">
            <span className="flex items-center gap-2">
              <span className="w-2 h-2 rounded-full bg-primary-container animate-pulse" />
              Serverga yuklanmoqda...
            </span>
            <span className="text-primary font-mono">{uploadProgress}%</span>
          </div>
          <div className="w-full bg-white/10 rounded-full h-2 overflow-hidden">
            <div
              className="h-full bg-primary-container rounded-full transition-all duration-300"
              style={{ width: `${uploadProgress}%` }}
            />
          </div>
        </div>
      );
    }

    if (phase === "processing") {
      return (
        <div className="mt-4 p-4 bg-surface-container rounded-xl border border-white/10">
          <div className="flex justify-between text-xs text-text-secondary mb-2 font-medium">
            <span className="flex items-center gap-2">
              <span className="w-2 h-2 rounded-full bg-primary-container animate-pulse" />
              Telegram storage kanalga yuklanmoqda...
            </span>
            <span className="text-primary font-mono">{jobProgress}%</span>
          </div>
          <div className="w-full bg-white/10 rounded-full h-2 overflow-hidden">
            <div
              className="h-full bg-primary-container rounded-full transition-all duration-500"
              style={{ width: `${Math.max(jobProgress, 8)}%` }}
            />
          </div>
          <p className="text-xs text-text-secondary mt-2">
            Jarayon tugaguncha oynani yopmang.
          </p>
        </div>
      );
    }

    if (phase === "done") {
      return (
        <div className="mt-4 p-4 bg-emerald-500/10 rounded-xl border border-emerald-500/30">
          <div className="flex items-center gap-2 text-emerald-400 font-medium text-sm">
            <span className="material-symbols-outlined text-lg">check_circle</span>
            <span>Video muvaffaqiyatli saqlandi!</span>
          </div>
        </div>
      );
    }

    if (phase === "failed" && errorMsg) {
      return (
        <div className="mt-4 p-4 bg-red-500/10 rounded-xl border border-red-500/30">
          <div className="flex items-start gap-2 text-red-300 text-xs">
            <span className="material-symbols-outlined text-base text-red-400 shrink-0">error</span>
            <div className="min-w-0 flex-1">
              <p className="font-semibold text-red-200">Xato yuz berdi</p>
              <p className="mt-0.5 break-words">{errorMsg}</p>
            </div>
          </div>
        </div>
      );
    }

    return null;
  };

  const footer = (
    <div className="flex flex-col-reverse sm:flex-row sm:justify-end gap-2.5">
      <button
        type="button"
        onClick={handleClose}
        disabled={isBusy}
        className="w-full sm:w-auto px-5 py-2.5 text-xs sm:text-sm font-medium text-text-secondary bg-transparent border border-white/10 rounded-xl hover:bg-white/5 hover:text-text-primary transition-all disabled:opacity-30 min-h-[44px]"
      >
        {phase === "done" ? "Yopish" : "Bekor qilish"}
      </button>
      {phase !== "done" && (
        <button
          type="button"
          onClick={submitVideo}
          disabled={isSubmitDisabled}
          className="w-full sm:w-auto px-5 py-2.5 text-xs sm:text-sm font-semibold text-white bg-primary-container rounded-xl hover:opacity-90 disabled:opacity-40 flex items-center justify-center gap-2 transition-all min-h-[44px]"
        >
          {isBusy ? (
            <>
              <span className="animate-spin material-symbols-outlined text-base">progress_activity</span>
              <span>{phase === "uploading" ? "Yuklanmoqda..." : "Jarayonda..."}</span>
            </>
          ) : (
            <>
              <span className="material-symbols-outlined text-base">save</span>
              <span>Saqlash</span>
            </>
          )}
        </button>
      )}
    </div>
  );

  return (
    <DraggableModal
      isOpen={isOpen}
      onClose={handleClose}
      preventClose={isBusy}
      title="Video yuklash yoki ulash"
      subtitle={entityName ? `${entityName} (ID: ${entityId ?? "-"})` : undefined}
      footer={footer}
      maxWidthClass="max-w-lg"
    >
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 mb-4">
        <div className={supportsParts ? "sm:col-span-2" : "sm:col-span-3"}>
          <label className="block text-xs font-medium text-text-secondary mb-1.5">
            Studiya nomi (Til)
          </label>
          <input
            type="text"
            placeholder="Masalan: O'zbekcha, Ruscha..."
            value={language}
            onChange={(e) => setLanguage(e.target.value)}
            disabled={isBusy}
            className="w-full bg-surface-container border border-white/10 rounded-xl px-3 py-2.5 text-text-primary focus:border-primary-container focus:outline-none text-sm disabled:opacity-50"
          />
        </div>

        {supportsParts && (
          <div>
            <label className="block text-xs font-medium text-text-secondary mb-1.5">
              Qism (ixtiyoriy)
            </label>
            <input
              type="number"
              min={1}
              placeholder="1, 2..."
              value={partNumber}
              onChange={(e) => setPartNumber(e.target.value)}
              disabled={isBusy}
              className="w-full bg-surface-container border border-white/10 rounded-xl px-3 py-2.5 text-text-primary focus:border-primary-container focus:outline-none text-sm disabled:opacity-50"
            />
          </div>
        )}
      </div>

      <label className="block text-xs font-medium text-text-secondary mb-2">
        Video manbasini tanlang
      </label>
      <div className="flex gap-1 mb-4 bg-surface-container rounded-xl p-1">
        <button
          type="button"
          onClick={() => {
            setUploadMethod("file");
            setErrorMsg(null);
            if (phase === "failed") setPhase("idle");
          }}
          disabled={isBusy}
          className={`flex-1 flex items-center justify-center gap-1.5 py-2.5 px-3 rounded-lg text-xs sm:text-sm font-medium transition-all min-h-[42px] ${
            uploadMethod === "file"
              ? "bg-primary-container text-white shadow-sm"
              : "text-text-secondary hover:text-text-primary hover:bg-white/5"
          }`}
        >
          <span className="material-symbols-outlined text-[18px]">upload_file</span>
          Fayl yuklash
        </button>
        <button
          type="button"
          onClick={() => {
            setUploadMethod("message");
            setErrorMsg(null);
            if (phase === "failed") setPhase("idle");
          }}
          disabled={isBusy}
          className={`flex-1 flex items-center justify-center gap-1.5 py-2.5 px-3 rounded-lg text-xs sm:text-sm font-medium transition-all min-h-[42px] ${
            uploadMethod === "message"
              ? "bg-primary-container text-white shadow-sm"
              : "text-text-secondary hover:text-text-primary hover:bg-white/5"
          }`}
        >
          <span className="material-symbols-outlined text-[18px]">link</span>
          Telegram Link / ID
        </button>
      </div>

      {uploadMethod === "file" ? (
        <FileDropzone
          file={selectedFile}
          onFileSelect={handleFilePicked}
          disabled={isBusy}
        />
      ) : (
        <div className="space-y-3">
          <div>
            <label className="block text-xs font-medium text-text-secondary mb-1.5">
              Storage kanaldagi xabar IDsi yoki Linki
            </label>
            <input
              type="text"
              placeholder="Masalan: 45 yoki https://t.me/c/12345/45"
              value={messageId}
              onChange={(e) => setMessageId(e.target.value)}
              disabled={isBusy}
              className="w-full bg-surface-container border border-white/10 rounded-xl p-3 text-text-primary focus:border-primary-container focus:outline-none placeholder-text-secondary/50 font-mono text-xs sm:text-sm"
            />
            {messageId.trim() && (
              <p className="mt-1.5 text-[11px] flex items-center gap-1.5">
                {parsedLinkId ? (
                  <span className="text-emerald-400">
                    ✓ Xabar ID aniqlandi: <b>#{parsedLinkId}</b>
                  </span>
                ) : (
                  <span className="text-red-400">
                    ✗ Xabar ID ajratib bo&apos;lmadi
                  </span>
                )}
              </p>
            )}
          </div>

          <label className="flex items-center gap-2 text-xs text-text-secondary cursor-pointer select-none">
            <input
              type="checkbox"
              checked={replaceExisting}
              onChange={(e) => setReplaceExisting(e.target.checked)}
              disabled={isBusy}
              className="w-4 h-4 rounded border-white/10 bg-surface-container text-primary-container focus:ring-primary-container"
            />
            <span>Mavjud videoni almashtirish (replace)</span>
          </label>

          {replaceExisting && (
            <input
              type="text"
              placeholder="Almashtirish sababi (majburiy)..."
              value={replaceReason}
              onChange={(e) => setReplaceReason(e.target.value)}
              disabled={isBusy}
              className="w-full bg-surface-container border border-white/10 rounded-xl px-3 py-2.5 text-text-primary focus:border-primary-container focus:outline-none text-xs"
            />
          )}
        </div>
      )}

      {renderProgress()}
    </DraggableModal>
  );
}
