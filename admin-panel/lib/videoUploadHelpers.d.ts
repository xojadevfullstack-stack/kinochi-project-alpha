export declare const ALLOWED_VIDEO_EXTENSIONS: string[];
export declare const MAX_VIDEO_SIZE_BYTES: number;
export declare function parseTelegramMessageId(input: string): number | null;
export declare function validateVideoFile(
  file: { name?: string; type?: string; size?: number } | null | undefined
): { ok: boolean; error?: string };
export declare function formatFileSize(bytes: number): string;
