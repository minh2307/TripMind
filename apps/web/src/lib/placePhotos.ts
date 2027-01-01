import { normalizeAreaName } from "@/lib/guestSearch";

export interface Photo {
  id: string;
  /** Address returned by Unsplash; its ixid parameter has to stay. */
  src: string;
  author: string;
  username: string;
  caption: string;
}

// Every photo was looked at and its own text names the place. Provinces and places without one show no photo.
// To add more: scripts/find_place_photos.py.
export const PROVINCE_PHOTOS: Record<string, Photo | undefined> = {
  "01": { id: "7oAFzGyemco", src: "https://images.unsplash.com/photo-1611195328596-d8dcf57f5cea?ixid=M3wxMTgzNjMxfDB8MXxzZWFyY2h8MXx8SG9hbiUyMEtpZW0lMjBMYWtlJTIwSGFub2l8ZW58MXwwfHx8MTc5ODgyMTAzMHww&ixlib=rb-4.1.0", author: "Harry Tran", username: "thanhharry", caption: "Cầu Thê Húc, Hồ Hoàn Kiếm" },
  "04": { id: "LZo6i_lTSbw", src: "https://images.unsplash.com/photo-1697015556424-756b0f152f0c?ixid=M3wxMTgzNjMxfDB8MXxzZWFyY2h8OXx8TmluaCUyMEJpbmglMjBUcmFuZyUyMEFufGVufDF8MHx8fDE3OTg4MjEwMzl8MA&ixlib=rb-4.1.0", author: "Huy Nguyen", username: "huynguyen_pch", caption: "Ruộng lúa Trùng Khánh, Cao Bằng" },
  "08": { id: "Ei7mGIWFlt4", src: "https://images.unsplash.com/photo-1685584280839-a51ba5a1908d?ixid=M3wxMTgzNjMxfDB8MXxzZWFyY2h8NXx8SGElMjBHaWFuZyUyMFZpZXRuYW18ZW58MXwwfHx8MTc5ODgyMTAzMXww&ixlib=rb-4.1.0", author: "Ryan Le", username: "ryan_le", caption: "Núi đồi Hà Giang" },
  "15": { id: "98g7OAwlWy0", src: "https://images.unsplash.com/photo-1732098407342-6b6a05e3da3d?ixid=M3wxMTgzNjMxfDB8MXxzZWFyY2h8NHx8VGhhaSUyME5ndXllbiUyMFZpZXRuYW18ZW58MXwwfHx8MTc5ODgyMTAzNHww&ixlib=rb-4.1.0", author: "Vivu Vietnam", username: "bttsg", caption: "Ruộng bậc thang Sa Pa" },
  "20": { id: "M-UW-TDyoYs", src: "https://images.unsplash.com/photo-1632992826018-d091b6fc0e09?ixid=M3wxMTgzNjMxfDB8MXxzZWFyY2h8OXx8UHUlMjBMdW9uZyUyMFRoYW5oJTIwSG9hJTIwVmlldG5hbXxlbnwxfDB8fHwxNzk4ODIxMDQwfDA&ixlib=rb-4.1.0", author: "Giles Freeman", username: "gilesy", caption: "Đường qua Thất Khê, Lạng Sơn" },
  "22": { id: "kG7pOXbBfNs", src: "https://images.unsplash.com/photo-1643029891412-92f9a81a8c16?ixid=M3wxMTgzNjMxfDB8MXxzZWFyY2h8MXx8SGElMjBMb25nJTIwQmF5fGVufDF8MHx8fDE3OTg4MjEwMzV8MA&ixlib=rb-4.1.0", author: "Marina Lobato", username: "mlobatopl", caption: "Vịnh Hạ Long" },
  "25": { id: "NI-nrcVHXvE", src: "https://images.unsplash.com/photo-1709064155843-fe1acf2998eb?ixid=M3wxMTgzNjMxfDB8MXxzZWFyY2h8MXx8TWFpJTIwQ2hhdSUyMFZpZXRuYW18ZW58MXwwfHx8MTc5ODgyMTAzN3ww&ixlib=rb-4.1.0", author: "Jean-Baptiste NORE", username: "jeanbaptistenore", caption: "Ruộng lúa Mai Châu" },
  "31": { id: "XCaN3qL-bQ4", src: "https://images.unsplash.com/photo-1722471467241-5327b98a4976?ixid=M3wxMTgzNjMxfDB8MXxzZWFyY2h8Mnx8Q2F0JTIwQmElMjBpc2xhbmQlMjBWaWV0bmFtfGVufDF8MHx8fDE3OTg4MjEwMzh8MA&ixlib=rb-4.1.0", author: "Ronin", username: "roninkgd", caption: "Vịnh Lan Hạ, Cát Bà" },
  "37": { id: "hUPK0QCg-y0", src: "https://images.unsplash.com/photo-1626743656249-5d8fa287b941?ixid=M3wxMTgzNjMxfDB8MXxzZWFyY2h8NHx8UGhvbmclMjBOaGElMjBRdWFuZyUyMEJpbmglMjBWaWV0bmFtfGVufDF8MHx8fDE3OTg4MjEwNDd8MA&ixlib=rb-4.1.0", author: "Thai Tong", username: "thaitong", caption: "Tràng An, Ninh Bình" },
  "46": { id: "HYeF2tme2fU", src: "https://images.unsplash.com/photo-1732682953527-b137648a0220?ixid=M3wxMTgzNjMxfDB8MXxzZWFyY2h8N3x8SHVlJTIwaW1wZXJpYWwlMjBjaXR5JTIwVmlldG5hbXxlbnwxfDB8fHwxNzk4ODIxMDQ4fDA&ixlib=rb-4.1.0", author: "Aman Shrivastava", username: "amansks91", caption: "Đại Nội Huế" },
  "48": { id: "BXErCS6Yam8", src: "https://images.unsplash.com/photo-1603054561323-09f79d5df183?ixid=M3wxMTgzNjMxfDB8MXxzZWFyY2h8MXx8QyVFMSVCQSVBN3UlMjBSJUUxJUJCJTkzbmclMjAlQzQlOTAlQzMlQTAlMjBOJUUxJUJBJUI1bmd8ZW58MXwwfHx8MTc5ODgyMDk4OHww&ixlib=rb-4.1.0", author: "Sandip Roy", username: "sandiproy_kolkata", caption: "Cầu Rồng, Đà Nẵng" },
  "56": { id: "dLkyhhC-e6Y", src: "https://images.unsplash.com/photo-1533002832-1721d16b4bb9?ixid=M3wxMTgzNjMxfDB8MXxzZWFyY2h8M3x8TmhhJTIwVHJhbmclMjBWaWV0bmFtfGVufDF8MHx8fDE3OTg4MjEwNTB8MA&ixlib=rb-4.1.0", author: "Huy", username: "huykutis", caption: "Bãi biển Nha Trang" },
  "66": { id: "xIpxaWFVgPw", src: "https://images.unsplash.com/photo-1684087599987-7ba8b208a35c?ixid=M3wxMTgzNjMxfDB8MXxzZWFyY2h8Nnx8UGh1JTIwWWVuJTIwVmlldG5hbXxlbnwxfDB8fHwxNzk4ODIxMDUxfDA&ixlib=rb-4.1.0", author: "Dong Pham", username: "dongpd1994", caption: "Phú Yên" },
  "68": { id: "ruMVSXYUhoI", src: "https://images.unsplash.com/photo-1626608017817-211d7c48177d?ixid=M3wxMTgzNjMxfDB8MXxzZWFyY2h8M3x8RGElMjBMYXQlMjBWaWV0bmFtfGVufDF8MHx8fDE3OTg4MjEwNTJ8MA&ixlib=rb-4.1.0", author: "Thai Tong", username: "thaitong", caption: "Thung lũng Tình Yêu, Đà Lạt" },
  "75": { id: "MAwm0i786wM", src: "https://images.unsplash.com/photo-1695615609263-2b8d158c84ad?ixid=M3wxMTgzNjMxfDB8MXxzZWFyY2h8Mnx8RG9uZyUyME5haSUyMFZpZXRuYW18ZW58MXwwfHx8MTc5ODgyMTA1M3ww&ixlib=rb-4.1.0", author: "Hang Hoang", username: "hangh", caption: "Hồ Trị An, Đồng Nai" },
  "79": { id: "soYzQJvctKI", src: "https://images.unsplash.com/photo-1521019795854-14e15f600980?ixid=M3wxMTgzNjMxfDB8MXxzZWFyY2h8MXx8SG8lMjBDaGklMjBNaW5oJTIwQ2l0eSUyMFZpZXRuYW0lMjBza3lsaW5lfGVufDF8MHx8fDE3OTg4MjEwNTN8MA&ixlib=rb-4.1.0", author: "Peter Nguyen", username: "peterng1618", caption: "Trung tâm TP.HCM" },
  "80": { id: "qIn7qf2yeSk", src: "https://images.unsplash.com/photo-1731052209437-5afd06bc0c9b?ixid=M3wxMTgzNjMxfDB8MXxzZWFyY2h8Mnx8QmElMjBEZW4lMjBtb3VudGFpbiUyMFRheSUyME5pbmh8ZW58MXwwfHx8MTc5ODgyMTA1NHww&ixlib=rb-4.1.0", author: "Vivu Vietnam", username: "bttsg", caption: "Núi Bà Đen, Tây Ninh" },
  "91": { id: "r6CIzamxaek", src: "https://images.unsplash.com/photo-1732243395944-cb3ff9311091?ixid=M3wxMTgzNjMxfDB8MXxzZWFyY2h8NHx8UGh1JTIwUXVvYyUyMFZpZXRuYW18ZW58MXwwfHx8MTc5ODgyMTA1Nnww&ixlib=rb-4.1.0", author: "Vivu Vietnam", username: "bttsg", caption: "Bãi Kem, Phú Quốc" },
  "96": { id: "bom1KiGtuR0", src: "https://images.unsplash.com/photo-1601106835242-df0921bad4f3?ixid=M3wxMTgzNjMxfDB8MXxzZWFyY2h8Mnx8Q2ElMjBNYXUlMjBWaWV0bmFtfGVufDF8MHx8fDE3OTg4MjEwNTd8MA&ixlib=rb-4.1.0", author: "Chanh Duong", username: "lemoniron", caption: "Thới Bình, Cà Mau" },
};

/** Key: province code, then the place name without accents. */
const PLACE_PHOTOS: Record<string, Photo | undefined> = {
  "79:dinh doc lap": { id: "i5jy3hkuGzU", src: "https://images.unsplash.com/photo-1592114714621-ccc6cacad26b?ixid=M3wxMTgzNjMxfDB8MXxzZWFyY2h8MXx8RGluaCUyMCVDNCU5MCVFMSVCQiU5OWMlMjBMJUUxJUJBJUFEcHxlbnwxfDB8fHwxNzk4ODIwOTg5fDA&ixlib=rb-4.1.0", author: "CreateTravel.tv", username: "greenmarketing", caption: "Dinh Độc Lập" },
  "48:cau rong": { id: "BXErCS6Yam8", src: "https://images.unsplash.com/photo-1603054561323-09f79d5df183?ixid=M3wxMTgzNjMxfDB8MXxzZWFyY2h8MXx8QyVFMSVCQSVBN3UlMjBSJUUxJUJCJTkzbmclMjAlQzQlOTAlQzMlQTAlMjBOJUUxJUJBJUI1bmd8ZW58MXwwfHx8MTc5ODgyMDk4OHww&ixlib=rb-4.1.0", author: "Sandip Roy", username: "sandiproy_kolkata", caption: "Cầu Rồng" },
  "01:ho hoan kiem": { id: "7oAFzGyemco", src: "https://images.unsplash.com/photo-1611195328596-d8dcf57f5cea?ixid=M3wxMTgzNjMxfDB8MXxzZWFyY2h8MXx8SG9hbiUyMEtpZW0lMjBMYWtlJTIwSGFub2l8ZW58MXwwfHx8MTc5ODgyMTAzMHww&ixlib=rb-4.1.0", author: "Harry Tran", username: "thanhharry", caption: "Cầu Thê Húc, Hồ Hoàn Kiếm" },
};

export function photoOfPlace(name: string, provinceCode: string): Photo | undefined {
  return PLACE_PHOTOS[`${provinceCode}:${normalizeAreaName(name)}`];
}
