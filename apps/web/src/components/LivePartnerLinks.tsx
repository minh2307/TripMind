"use client";

import { useEffect, useState, type MouseEvent } from "react";
import { API_BASE_URL, ApiError, apiFetch, type AffiliateLinkItem } from "@/lib/api";

export function LivePartnerLinks({ destinationId, itineraryId }: { destinationId: string; itineraryId: string }) {
  const [items, setItems] = useState<AffiliateLinkItem[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [opening, setOpening] = useState(false);
  useEffect(() => {
    const controller = new AbortController();
    setItems([]);
    setError(null);
    const params = new URLSearchParams({ destination_id: destinationId, itinerary_id: itineraryId });
    apiFetch<{ items: AffiliateLinkItem[] }>(`/api/v1/affiliate/links?${params}`, { signal: controller.signal })
      .then((result) => {
        if (!controller.signal.aborted) {
          setItems(result.items.filter((link) => link.destination_id === destinationId && link.itinerary_id === itineraryId && link.context_token));
        }
      })
      .catch(() => {});
    return () => controller.abort();
  }, [destinationId, itineraryId]);

  async function follow(event: MouseEvent<HTMLAnchorElement>, path: string) {
    event.preventDefault();
    if (opening) return;
    setOpening(true);
    setError(null);
    const popup = window.open("about:blank", "_blank");
    if (popup) popup.opener = null;
    try {
      const { url } = await apiFetch<{ url: string }>(path, {
        headers: { Accept: "application/json" }, referrerPolicy: "no-referrer", cache: "no-store",
      });
      const target = new URL(url);
      if (!["https:", "http:"].includes(target.protocol)) throw new Error("Invalid partner URL");
      if (popup) popup.location.replace(target.href);
      else window.location.assign(target.href);
    } catch (err) {
      popup?.close();
      setError(err instanceof ApiError ? err.message : "Không thể mở liên kết đối tác. Vui lòng thử lại.");
    } finally {
      setOpening(false);
    }
  }

  if (!items.length) return null;
  return (
    <div className="space-y-1 text-body-sm">
      <ul className="flex flex-wrap gap-2">
        {items.map((link) => {
          const params = new URLSearchParams({ partner_id: link.partner_id, context_token: link.context_token! });
          const path = `/api/v1/affiliate/redirect?${params}`;
          return (
            <li key={link.link_id ?? link.partner_id}>
              <a href={`${API_BASE_URL}${path}`} target="_blank" rel="noreferrer"
                onClick={(event) => void follow(event, path)} className="font-semibold text-primary underline">
                Liên kết đối tác · {link.partner_name}
              </a>
            </li>
          );
        })}
      </ul>
      {error && <p role="alert" className="text-error">{error}</p>}
    </div>
  );
}
