"use client";

import type { DailyWeatherResponse, HourlyWeatherResponse } from "@/lib/api";

const ICON_GLYPHS: Record<string, string> = {
  sun: "wb_sunny",
  cloud_sun: "partly_cloudy_day",
  fog: "foggy",
  rain: "rainy",
  storm: "thunderstorm",
  cloud: "cloud",
};

function formatShortDate(isoDate: string): string {
  const parts = isoDate.split("-");
  if (parts.length !== 3) return isoDate;
  return `${parts[2]}/${parts[1]}`;
}

function WeatherGlyph({ icon, warning }: { icon: string; warning: boolean }) {
  return (
    <span
      className={`material-symbols-outlined text-[16px] ${
        warning ? "text-tertiary" : "text-primary-container"
      }`}
    >
      {ICON_GLYPHS[icon] || "cloud"}
    </span>
  );
}

export function DailyWeatherStrip({
  weather,
  loading = false,
  compact = false,
  selectedDate = null,
  onSelectDate,
}: {
  weather: DailyWeatherResponse | null;
  loading?: boolean;
  compact?: boolean;
  selectedDate?: string | null;
  onSelectDate?: (date: string | null) => void;
}) {
  if (loading && !weather) {
    return (
      <div className="rounded-xl border border-outline-variant bg-surface-container-lowest px-3.5 py-2.5 text-body-sm text-on-surface-variant">
        Đang tải dự báo thời tiết...
      </div>
    );
  }

  if (!weather) return null;

  if (weather.days.length === 0) {
    if (!weather.message) return null;
    return (
      <div className="rounded-xl border border-outline-variant bg-surface-container-lowest px-3.5 py-2.5 flex items-center gap-2 text-body-sm text-on-surface-variant">
        <span className="material-symbols-outlined text-[16px] text-primary">partly_cloudy_day</span>
        <span>{weather.message}</span>
      </div>
    );
  }

  return (
    <div className="rounded-xl border border-outline-variant bg-surface-container-lowest p-3 space-y-2">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="inline-flex items-center gap-1.5 text-body-sm font-semibold text-on-surface">
          <span className="material-symbols-outlined text-[16px] text-primary-container">
            partly_cloudy_day
          </span>
          <span>Dự báo thời tiết các ngày đi</span>
        </span>
        {weather.has_rain_warning ? (
          <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-tertiary-fixed border border-tertiary-fixed-dim text-on-tertiary-fixed-variant font-mono-sm text-mono-sm font-semibold">
            {compact ? "Có ngày mưa • Mang áo mưa" : "Có ngày mưa • Cân nhắc Plan B"}
          </span>
        ) : (
          <span className="font-mono-sm text-mono-sm text-primary">Thời tiết thuận lợi</span>
        )}
      </div>

      <div className="flex items-center gap-2 overflow-x-auto pb-0.5">
        {weather.days.map((d) => {
          const isSelected = selectedDate === d.date;
          const tempText =
            d.temp_min_c !== null && d.temp_max_c !== null
              ? `${Math.round(d.temp_min_c)}–${Math.round(d.temp_max_c)}°C`
              : "—";
          const baseCls =
            "shrink-0 rounded-lg border px-2.5 py-1.5 text-left transition-colors duration-150";
          const stateCls = isSelected
            ? "border-primary bg-primary-fixed/70 text-on-primary-fixed"
            : d.is_rain_warning
              ? "border-tertiary-fixed-dim bg-tertiary-fixed/40 text-on-surface"
              : "border-outline-variant bg-surface text-on-surface";

          const content = (
            <>
              <div className="flex items-center gap-1.5">
                <WeatherGlyph icon={d.icon} warning={d.is_rain_warning} />
                <span className="font-mono-sm font-semibold">{formatShortDate(d.date)}</span>
              </div>
              <div className="mt-0.5 flex items-center gap-1.5 font-mono-sm text-[11px] text-on-surface-variant">
                <span>{tempText}</span>
                {d.precip_prob_pct !== null && (
                  <span className={d.is_rain_warning ? "text-tertiary font-semibold" : ""}>
                    • {d.precip_prob_pct}%
                  </span>
                )}
              </div>
            </>
          );

          if (onSelectDate) {
            return (
              <button
                key={d.date}
                type="button"
                onClick={() => onSelectDate(isSelected ? null : d.date)}
                title={`${d.date}: ${d.condition_label}`}
                className={`${baseCls} ${stateCls} hover:border-primary-container`}
              >
                {content}
              </button>
            );
          }

          return (
            <div key={d.date} title={`${d.date}: ${d.condition_label}`} className={`${baseCls} ${stateCls}`}>
              {content}
            </div>
          );
        })}
      </div>

      {weather.status === "PARTIAL" && weather.message && (
        <p className="text-[11px] text-on-surface-variant">{weather.message}</p>
      )}
    </div>
  );
}

export function HourlyWeatherStrip({
  weather,
  loading = false,
  highlightTime = "",
}: {
  weather: HourlyWeatherResponse | null;
  loading?: boolean;
  highlightTime?: string;
}) {
  if (loading && !weather) {
    return (
      <div className="rounded-xl border border-outline-variant bg-surface-container-low px-3.5 py-2.5 text-body-sm text-on-surface-variant">
        Đang tải dự báo theo giờ quanh điểm đón...
      </div>
    );
  }

  if (!weather) return null;

  if (weather.slots.length === 0) {
    if (!weather.message) return null;
    return (
      <div className="rounded-xl border border-outline-variant bg-surface-container-low px-3.5 py-2.5 text-body-sm text-on-surface-variant">
        {weather.message}
      </div>
    );
  }

  const hourMatch = highlightTime.trim().match(/^(\d{1,2}):/);
  const targetHour = hourMatch ? hourMatch[1].padStart(2, "0") : "";

  return (
    <div className="rounded-xl border border-outline-variant bg-surface-container-low p-3.5 space-y-2.5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="inline-flex items-center gap-1.5 text-body-sm font-semibold text-on-surface">
          <span className="material-symbols-outlined text-[17px] text-primary-container">schedule</span>
          <span>Thời tiết theo giờ quanh điểm đón ({formatShortDate(weather.date)})</span>
        </span>
        {weather.has_rain_warning ? (
          <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full bg-tertiary-fixed border border-tertiary-fixed-dim text-on-tertiary-fixed-variant font-mono-sm font-semibold">
            Cảnh báo mưa sắp tới
          </span>
        ) : (
          <span className="font-mono-sm text-primary font-semibold">
            {weather.slots.some((slot) => slot.icon === "rain" || slot.icon === "storm")
              ? "Có thể mưa nhỏ"
              : "Khô ráo trong ca dẫn"}
          </span>
        )}
      </div>

      <div className="flex items-center gap-2 overflow-x-auto pb-0.5">
        {weather.slots.map((slot) => {
          const isMeetingHour = Boolean(targetHour && slot.time.startsWith(`${targetHour}:`));
          return (
            <div
              key={slot.time}
              title={`${slot.time}: ${slot.condition_label}`}
              className={`shrink-0 rounded-lg border px-3 py-2 ${
                slot.is_rain_warning
                  ? "border-tertiary-fixed-dim bg-tertiary-fixed/50"
                  : isMeetingHour
                    ? "border-primary bg-primary-fixed/50"
                    : "border-outline-variant bg-surface-container-lowest"
              }`}
            >
              <div className="flex items-center gap-1.5">
                <WeatherGlyph icon={slot.icon} warning={slot.is_rain_warning} />
                <span className="font-mono-sm font-semibold text-on-surface">{slot.time}</span>
                {isMeetingHour && (
                  <span className="px-1.5 py-0.2 rounded bg-primary text-on-primary text-[10px] font-mono-sm">
                    Giờ đón
                  </span>
                )}
              </div>
              <div className="mt-1 font-mono-sm text-[11px] text-on-surface-variant">
                {slot.temp_c !== null ? `${Math.round(slot.temp_c)}°C` : "—"}
                {slot.precip_prob_pct !== null && (
                  <span className={slot.is_rain_warning ? "text-tertiary font-semibold" : ""}>
                    {" "}
                    • {slot.precip_prob_pct}% mưa
                  </span>
                )}
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
