import { maxImageBytes, maxPhotos, type Photos, type ImageRole } from "@/lib/contracts";
import type { Meal } from "@/lib/journal";

export async function compressImage(file: File): Promise<File> {
  if (!file.type.startsWith("image/") || file.size > 32 * 1024 * 1024) throw new Error("请选一张小于 32 MB 的照片。");
  const image = new Image();
  const source = URL.createObjectURL(file);
  try {
    image.src = source;
    await image.decode();
    const canvas = document.createElement("canvas");
    const ctx = canvas.getContext("2d");
    if (!ctx) throw new Error();
    for (const maxEdge of [1920, 1440, 1024]) {
      const ratio = Math.min(1, maxEdge / Math.max(image.naturalWidth, image.naturalHeight));
      canvas.width = Math.max(1, Math.round(image.naturalWidth * ratio));
      canvas.height = Math.max(1, Math.round(image.naturalHeight * ratio));
      ctx.fillStyle = "white";
      ctx.fillRect(0, 0, canvas.width, canvas.height);
      ctx.drawImage(image, 0, 0, canvas.width, canvas.height);
      const blob = await new Promise<Blob | null>(resolve => canvas.toBlob(resolve, "image/jpeg", 0.86));
      if (blob && blob.size <= maxImageBytes) return new File([blob], "photo.jpg", { type: "image/jpeg" });
    }
  } catch {
    throw new Error("照片无法读取，请尝试 JPEG 或 PNG 格式。");
  } finally {
    URL.revokeObjectURL(source);
  }
  throw new Error("照片压缩后仍过大，请换一张照片。");
}

export function beforePhotos(photos: Photos, roles: ImageRole[]) {
  if (roles.includes("after")) return [];
  // Reserve a slot for the follow-up photo.
  return photos.filter((_, index) => roles[index] === "before" || roles[index] === "food").slice(0, maxPhotos - 1);
}

// The cache lives only as long as this signed-in page. No image enters the ledger.
export function createPhotoCache() {
  const lifetime = 4 * 60 * 60 * 1000;
  const items = new Map<string, { files: Photos; expires: number; timer: number }>();
  function forget(key: string) {
    window.clearTimeout(items.get(key)?.timer);
    items.delete(key);
  }
  return {
    remember(day: string, meal: Meal, files: Photos) {
      const key = day + meal;
      const previous = items.get(key);
      if (previous && files.length === previous.files.length && files.every((file, i) => file === previous.files[i])) return;
      forget(key);
      if (!files.length) return;
      items.set(key, { files, expires: Date.now() + lifetime, timer: window.setTimeout(() => forget(key), lifetime) });
    },
    get(day: string, meal: Meal) {
      const item = items.get(day + meal);
      return item && item.expires > Date.now() ? item.files : [];
    },
    remove(day: string, meal: Meal) { forget(day + meal); },
    clear() { for (const key of items.keys()) forget(key); },
  };
}
export type PhotoCache = ReturnType<typeof createPhotoCache>;
