import type { Photo } from "@/lib/placePhotos";

const REFERRAL = "utm_source=tripmind&utm_medium=referral";

/** A checked photo with the credit Unsplash asks for, or a plain panel when no photo of the place was verified. */
export function PlacePhoto({ photo }: { photo?: Photo | null }) {
  if (!photo) {
    return (
      <div className="flex h-full w-full items-center justify-center text-on-surface-variant" aria-hidden="true">
        <span className="material-symbols-outlined text-[40px]">map</span>
      </div>
    );
  }
  return (
    <>
      {/* Unsplash requires its own image address, so the picture is not copied or proxied. */}
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img alt={photo.caption} loading="lazy" className="h-full w-full object-cover"
        src={`${photo.src}&auto=format&fit=crop&w=800&h=360&q=70`} />
      <p className="absolute bottom-0 inset-x-0 truncate bg-black/60 px-2 py-0.5 text-[12px] text-white">
        {photo.caption} • Ảnh:{" "}
        <a className="underline" target="_blank" rel="noreferrer" href={`https://unsplash.com/@${photo.username}?${REFERRAL}`}>{photo.author}</a>
        {" / "}
        <a className="underline" target="_blank" rel="noreferrer" href={`https://unsplash.com/photos/${photo.id}?${REFERRAL}`}>Unsplash</a>
      </p>
    </>
  );
}
