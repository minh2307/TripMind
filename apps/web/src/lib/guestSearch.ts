import { apiFetch, type AdminUnitItem, type DestinationItem } from "@/lib/api";

const TOPICS: [category: string, words: string[]][] = [
  ["FOOD", ["ăn", "ăn gì", "ăn uống", "quán ăn", "món ăn", "ẩm thực", "quán", "món", "hải sản", "nhà hàng", "cà phê"]],
  ["CULTURE", ["bảo tàng", "chùa", "di tích", "văn hóa", "đền", "phố cổ"]],
  ["BEACH", ["biển", "bãi biển", "bãi tắm"]],
  ["MOUNTAIN", ["núi", "leo núi"]],
  ["ENTERTAINMENT", ["vui chơi", "giải trí", "công viên"]],
];
// Narrower than their category and usually part of the place's name, so worth searching by name first.
const NAMED_TOPICS = ["bảo tàng", "chùa", "đền", "hải sản", "cà phê", "công viên"];
// The catalogue has no lodging or people, so a topic word next to these must not stand in for them.
const UNSUPPORTED = ["khách sạn", "homestay", "resort", "nhà nghỉ", "hướng dẫn viên"];
// Words that carry no search meaning. What is left after them, the topic and the area is a name or a detail.
const FILLER = [
  "ở", "tại", "gần", "đây", "đâu", "đó", "nào", "gì", "có", "là", "và", "với", "cho", "tôi", "mình", "chúng", "giúp", "hãy",
  "xin", "chào", "muốn", "nên", "cần", "được", "không", "thế", "như", "những", "các", "một", "vài", "mấy", "mấy giờ",
  "bao nhiêu", "bao lâu", "mất", "mở cửa", "đóng cửa", "giá", "vé", "đi", "đến", "từ", "về", "chơi", "vui", "xem", "thăm",
  "ghé", "tham quan", "chụp ảnh", "du lịch", "địa điểm", "điểm đến", "điểm", "nơi", "chỗ", "nổi tiếng", "nổi bật", "đẹp",
  "ngon", "hay", "tốt", "hơn", "nhất", "rẻ", "vắng", "gợi ý", "đề xuất", "tìm", "kiếm", "lịch trình", "kế hoạch", "chuyến",
  "ngân sách", "tự túc", "dưới", "trên", "khoảng", "tầm", "trời mưa", "mưa", "nắng", "khi", "nếu", "vào", "tháng", "hôm nay",
  "ngày mai", "cuối tuần", "buổi sáng", "buổi trưa", "buổi tối", "gia đình", "trẻ em", "trung tâm", "quận", "huyện",
  "cả nước", "toàn quốc", "việt nam",
];
const COUNTED = ["ngày", "đêm", "người", "nghìn", "ngàn", "triệu", "đồng", "giờ", "km"];
const AREA_PREFIX = /^(thành phố|tỉnh|tp\.?|phường|xã|đặc khu|thị trấn|thị xã)\s+/i;

const fold = (text: string) =>
  text.normalize("NFD").replace(/\p{M}/gu, "").replace(/đ/gi, "d");

/** Area names compare without accents, case or repeated spaces. */
export const normalizeAreaName = (value: string) => fold(value).toLowerCase().trim().replace(/\s+/g, " ");

const bareName = (value: string) => value.normalize("NFC").trim().replace(AREA_PREFIX, "");

/** Move the tone mark to the end, so "Hoà" and "Hòa" are the same word. */
function toneless(word: string) {
  const parts = word.toLowerCase().normalize("NFD");
  const tone = /[\u0300\u0301\u0303\u0309\u0323]/g;
  return parts.replace(tone, "") + (parts.match(tone) ?? []).join("");
}

const splitWords = (text: string) => [...text.matchAll(/[\p{L}\p{N}]+/gu)];

/** The API matches substrings without accents: "phở" also finds "Phòng". Short queries must match whole words. */
function namesQuery(item: DestinationItem, query: string) {
  const wanted = splitWords(query.normalize("NFC")).map((match) => match[0]);
  if (wanted.length > 2) return true;
  const plain = wanted.every((word) => fold(word) === word);
  const words = splitWords(item.canonical_name.normalize("NFC")).map((match) => match[0]);
  return words.some((_, start) => wanted.every((word, offset) => {
    const found = words[start + offset];
    if (!found) return false;
    // Many catalogue names were entered without accents, so those still match an accented question.
    return plain || fold(found) === found
      ? fold(found).toLowerCase() === fold(word).toLowerCase()
      : toneless(found) === toneless(word);
  }));
}

/** Resolve a town or ward by its exact name, inside one province when that is known. */
async function findArea(name: string, provinceId?: string) {
  const query = new URLSearchParams({ q: bareName(name).slice(0, 120), include_legacy_aliases: "true" });
  const { items } = await apiFetch<{ items: AdminUnitItem[] }>(`/api/v1/admin-units?${query}`);
  const wanted = normalizeAreaName(bareName(name));
  const inside = items.filter((unit) => !provinceId || unit.parent_id === provinceId);
  const current = inside.filter((unit) => normalizeAreaName(bareName(unit.name)) === wanted);
  const matches = current.length ? current
    : inside.filter((unit) => unit.legacy_aliases?.some((alias) => normalizeAreaName(bareName(alias.alias_name)) === wanted));
  const wards = matches.filter((unit) => /^phường/i.test(unit.name));
  return matches.find((unit) => unit.level_type === "PROVINCE_CITY")
    ?? (matches.length === 1 ? matches[0] : wards.length === 1 ? wards[0] : undefined);
}

type Word = { text: string; key: string; at: number; end: number; startsClause: boolean; kind?: "area" | "topic" | "filler" };

/** Answer a signed-out question with places GET /destinations can actually match, or with none. */
export async function searchPlacesForGuest(question: string, provinces: AdminUnitItem[], selectedProvince: string) {
  const text = question.normalize("NFC").trim().replace(/(?<![\p{L}\p{N}])(?:tp[.\s]*)?hcm(?![\p{L}\p{N}])|tphcm/giu, "TP.HCM");
  const lower = text.toLowerCase();
  // Only ignore accents when the traveler typed none: "bơ" must not match "bờ".
  const plain = fold(lower) === lower;
  const shouting = text === text.toUpperCase();
  const key = (value: string) => (plain ? fold(value.toLowerCase()) : toneless(value));
  const words: Word[] = splitWords(text).map((match) => ({
    text: match[0], key: key(match[0]), at: match.index, end: match.index + match[0].length,
    startsClause: /[,.?!;:]\s+$/.test(text.slice(0, match.index)),
  }));
  const textOf = (span: Word[]) => (span.length ? text.slice(span[0].at, span[span.length - 1].end) : "");
  const isCapital = (word: Word) => !shouting && /^\p{Lu}/u.test(word.text);

  /** Every place where these words occur among the words that have no label yet. */
  const spansOf = (phrase: string) => {
    const keys = splitWords(phrase.normalize("NFC")).map((match) => key(match[0]));
    return words.map((_, start) => words.slice(start, start + keys.length))
      .filter((span) => keys.length && span.length === keys.length && span.every((word, at) => !word.kind && word.key === keys[at]));
  };
  const label = (span: Word[], kind: Word["kind"]) => span.forEach((word) => { word.kind = kind; });
  const labelAll = (phrases: string[], kind: Word["kind"]) =>
    [...phrases].sort((a, b) => b.length - a.length).forEach((phrase) => spansOf(phrase).forEach((span) => label(span, kind)));
  const previous = (span: Word[]) => words[words.indexOf(span[0]) - 1];
  const isPreposition = (word?: Word) => word !== undefined && (word.key === key("ở") || word.key === key("tại"));

  const unsupported = UNSUPPORTED.some((phrase) => spansOf(phrase).length > 0);

  // 1. Area: the one after "ở"/"tại" wins, then the last one. A longer name claims its words first.
  const areas: { unit: AdminUnitItem; name: string; span: Word[] }[] = [];
  for (const { unit, name } of provinces
    .flatMap((unit) => [unit.name, ...(unit.legacy_aliases ?? []).map((alias) => alias.alias_name)]
      .flatMap((name) => [name, bareName(name)]).map((name) => ({ unit, name })))
    .sort((a, b) => b.name.length - a.name.length)) {
    for (const span of name.length > 1 ? spansOf(name) : []) {
      label(span, "area");
      areas.push({ unit, name: bareName(name), span });
    }
  }
  areas.sort((a, b) => a.span[0].at - b.span[0].at);
  const chosen = areas.findLast(({ span }) => isPreposition(previous(span))) ?? areas.at(-1);
  const others = areas.filter((item) => item !== chosen);
  others.forEach(({ span }) => label(span, undefined));

  // 2. Topic and words without search meaning.
  // Without accents, single words are ambiguous: "an" is also in "Hoi An", "den" is also "đến".
  const usable = (phrases: string[]) => phrases.filter((phrase) => !plain || phrase.includes(" "));
  const topic = TOPICS.find(([, phrases]) => usable(phrases).some((phrase) => spansOf(phrase).length));
  const category = unsupported ? undefined : topic?.[0];
  const namedTopic = usable(NAMED_TOPICS).find((phrase) => topic?.[1].includes(phrase) && spansOf(phrase).length);
  labelAll(TOPICS.flatMap(([, phrases]) => usable(phrases)), "topic");
  let numberedDistrict = false;
  words.forEach((word, index) => {
    if (word.kind || !/^\d+\p{L}{0,3}$/u.test(word.key)) return;
    const before = words[index - 1]?.key;
    if (before === key("quận") || before === key("phường")) { numberedDistrict = true; label([words[index - 1]], "filler"); }
    label([word], "filler"); // "3 ngày", "100k", "2 triệu"
    if (COUNTED.some((unit) => key(unit) === words[index + 1]?.key)) label([words[index + 1]], "filler");
  });
  labelAll(FILLER, "filler");
  // "Từ Đà Nẵng đến Huế": the other area is part of the route, while in "Phở Nam Định" it is part of a name.
  others.forEach(({ span }) => { if (!previous(span) || previous(span).kind === "filler") label(span, "filler"); });

  // 3. Where to search, narrowest first.
  let where: (AdminUnitItem | undefined)[] = [];
  let unknownArea = numberedDistrict && !chosen;
  if (chosen) {
    // A merged province keeps its big towns as aliases; "Vũng Tàu" should not answer with central Ho Chi Minh City.
    const provinceNames = [chosen.unit.name, ...(chosen.unit.legacy_aliases ?? []).map((alias) => alias.alias_name)]
      .filter((name) => /^(tỉnh|thành phố)\s/i.test(name)).map((name) => normalizeAreaName(bareName(name)));
    const isTown = ![...provinceNames, "tp.hcm", "sai gon"].includes(normalizeAreaName(chosen.name));
    const town = isTown ? await findArea(chosen.name, chosen.unit.id) : undefined;
    where = town ? [town, chosen.unit] : [chosen.unit];
  } else {
    const start = words.findLastIndex(isPreposition) + 1;
    const place: Word[] = [];
    for (const word of start ? words.slice(start) : []) {
      if (word.kind || word.startsClause || place.length === 5 || (place.length && isCapital(place[0]) && !isCapital(word))) break;
      place.push(word);
    }
    const unit = place.length ? await findArea(textOf(place)) : undefined;
    if (unit) {
      label(place, "area");
      where = [unit];
    } else if (place.length === 1 || (place.length && !isCapital(place[0]))) unknownArea = true;
  }
  if (!where.length) where = [provinces.find((unit) => unit.unit_code === selectedProvince)];

  // 4. What to search.
  /** Longest run of neighbouring words that pass, provided it holds something beyond topic and filler. */
  const longestRun = (accept: (word: Word, first: boolean) => boolean) => {
    const runs: Word[][] = [[]];
    for (const word of words) {
      if (word.startsClause || !accept(word, !runs[runs.length - 1].length)) runs.push([]);
      if (accept(word, !runs[runs.length - 1].length)) runs[runs.length - 1].push(word);
    }
    return runs.filter((run) => run.some((word) => !word.kind)).sort((a, b) => b.length - a.length)[0] ?? [];
  };
  const properName = longestRun((word, first) => word.kind !== "area" && !(first && word.kind === "filler")
    && (isCapital(word) || (!first && /^\p{N}/u.test(word.text))));
  const name = properName.length > 1 ? textOf(properName) : "";
  const detail = textOf(longestRun((word) => word.kind !== "area" && word.kind !== "filler"));

  const areaWords = words.filter((word) => word.kind === "area");
  const beforeArea = areaWords.length
    ? text.slice(0, areaWords[0].at).replace(/(?:^|\s)(?:ở|tại|o|tai)\s*$/i, "").replace(/[\s,.?!;:]+$/, "") : "";
  // "Vịnh Hạ Long": the name runs into the area word.
  const areaEnd = words.findLastIndex((word) => word.kind === "area");
  let nameStart = areaEnd;
  while (nameStart > 0 && words[nameStart - 1].kind !== "filler" && !words[nameStart].startsClause) nameStart -= 1;
  const withArea = areaEnd < 0 ? [] : words.slice(nameStart, areaEnd + 1);
  const namesArea = withArea.some((word) => word.kind !== "area")
    && !(category === "FOOD" && withArea.every((word) => word.kind));

  let area = where[0];
  const asked = new Set<string>();
  const search = async (filter: { q?: string; category?: string }, units = where) => {
    for (const unit of units) {
      const params = new URLSearchParams({ page_size: filter.q ? "50" : "3" });
      if (unit) params.set("admin_unit", unit.unit_code);
      if (filter.q) params.set("q", filter.q.slice(0, 200));
      if (filter.category) params.set("category", filter.category);
      if (asked.has(params.toString())) continue;
      asked.add(params.toString());
      const { q } = filter;
      let items = (await apiFetch<{ items: DestinationItem[] }>(`/api/v1/destinations?${params}`)).items ?? [];
      if (q) {
        const exact = (item: DestinationItem) => Number(normalizeAreaName(item.canonical_name) === normalizeAreaName(q));
        items = items.filter((item) => namesQuery(item, q)).sort((a, b) => exact(b) - exact(a));
      }
      if (items.length) {
        area = unit;
        return items.slice(0, 3);
      }
    }
    return [];
  };
  const answer = (items: DestinationItem[], shown?: string) => ({ items, area: area?.name, category: shown });

  const typed = text.replace(/[\s.?!]+$/, "");
  if (unsupported) return answer(await search({ q: typed }));
  if (words.some((word) => !word.kind)) {
    // A name typed in full beats every guess below.
    const items = await search({ q: typed }, [undefined]);
    if (items.length) return answer(items);
  }
  if (unknownArea) return answer([]);
  if (detail && beforeArea) {
    const items = await search({ q: beforeArea });
    if (items.length) return answer(items);
  }
  if (namesArea) {
    const items = await search({ q: textOf(withArea) });
    if (items.length) return answer(items);
  }
  let named = name || detail;
  if (named && category) {
    // "Leo núi Sa Pa", "ăn gì ở Ba Đình Hà Nội": what is left may be a town rather than a place.
    const left = longestRun((word) => !word.kind);
    const unit = left.length && left.length < 5 ? await findArea(textOf(left), chosen?.unit.id) : undefined;
    if (unit) {
      where = [unit];
      area = unit;
      named = "";
    }
  }
  if (named) {
    for (const q of new Set(detail.includes(name) ? [detail, named] : [named])) {
      const items = q === beforeArea ? [] : await search({ q });
      if (items.length) return answer(items);
    }
    // Places of the right kind in the right area still help; anything wider would be unrelated.
    if (name || !category || !where[0]) return answer([]);
  }
  if (category) {
    const items = namedTopic ? await search({ q: namedTopic, category }) : [];
    return answer(items.length ? items : await search({ category }), category);
  }
  return answer(await search(where[0] ? {} : { q: typed }));
}
